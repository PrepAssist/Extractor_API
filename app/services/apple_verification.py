import httpx
import logging

logger = logging.getLogger("prepassist.iap")

class AppleVerificationError(Exception):
    """Custom exception for Apple Verification failures."""
    def __init__(self, message: str, status_code: int = None):
        super().__init__(message)
        self.status_code = status_code


class AppleVerificationService:
    PRODUCTION_URL = "https://buy.itunes.apple.com/verifyReceipt"
    SANDBOX_URL = "https://sandbox.itunes.apple.com/verifyReceipt"

    def __init__(self, password: str = None):
        self.password = password

    async def verify_receipt(self, receipt_data: str) -> dict:
        """
        Verify Apple StoreKit receipt with Apple servers.
        Supports automatic sandbox fallback if a sandbox receipt is sent to production (status code 21007).
        """
        payload = {"receipt-data": receipt_data}
        if self.password:
            payload["password"] = self.password

        logger.info("[IAP-Backend] Contacting Apple Production receipt verification server...")
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(self.PRODUCTION_URL, json=payload)
                response.raise_for_status()
                data = response.json()

                status = data.get("status")
                logger.info(f"[IAP-Backend] Production verification status: {status}")

                if status == 21007:
                    logger.info("[IAP-Backend] Sandbox receipt detected. Falling back to Sandbox verification server...")
                    response = await client.post(self.SANDBOX_URL, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    status = data.get("status")
                    logger.info(f"[IAP-Backend] Sandbox verification status: {status}")

                if status != 0:
                    logger.error(f"[IAP-Backend] Apple verification failed with status: {status}")
                    raise AppleVerificationError(f"Apple verification failed with status: {status}", status_code=status)

                return data
        except httpx.HTTPError as e:
            logger.error(f"[IAP-Backend] Network error contacting Apple servers: {e}")
            raise AppleVerificationError(f"HTTP connection to Apple server failed: {str(e)}")
        except Exception as e:
            logger.error(f"[IAP-Backend] Unexpected verification error: {e}")
            raise AppleVerificationError(f"Verification error: {str(e)}")


    def extract_transaction(self, verification_response: dict, transaction_id: str) -> dict:
        """
        Finds and extracts a specific transaction matching transaction_id or original_transaction_id.
        Always trust Apple's response for transaction details and product_id mapping.
        """
        # Under StoreKit 1, the response contains `receipt` dict
        # and optionally `latest_receipt_info` list (for subscriptions).
        receipt = verification_response.get("receipt", {})
        in_app_purchases = receipt.get("in_app", [])
        latest_receipt_info = verification_response.get("latest_receipt_info", [])

        # Combine both transaction sources
        all_transactions = in_app_purchases + latest_receipt_info
        
        logger.info(f"[IAP-Backend] Searching through {len(all_transactions)} verification transactions for transactionId: {transaction_id}")

        for tx in all_transactions:
            tx_id = tx.get("transaction_id")
            orig_tx_id = tx.get("original_transaction_id")
            
            # Match by transaction_id or original_transaction_id
            if tx_id == transaction_id or orig_tx_id == transaction_id:
                logger.info(f"[IAP-Backend] Found matching transaction: {tx_id} (Product: {tx.get('product_id')})")
                return {
                    "productId": tx.get("product_id"),
                    "transactionId": tx_id,
                    "originalTransactionId": orig_tx_id,
                    "purchaseDate": tx.get("purchase_date"),
                    "expiryDate": tx.get("expires_date"), # Subscription expiry date (if subscription)
                    "quantity": int(tx.get("quantity", 1)),
                    "isTrialPeriod": tx.get("is_trial_period") == "true",
                    "environment": "Sandbox" if verification_response.get("environment") == "Sandbox" else "Production"
                }

        raise AppleVerificationError(f"Transaction ID {transaction_id} not found in verified receipt info.", status_code=404)

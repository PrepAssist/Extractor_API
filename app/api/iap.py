from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from typing import Optional
import logging
import jwt
from datetime import datetime

from app.auth.dependencies import get_current_user
from app.auth.models import CurrentUser
from app.firebase.firestore import db
from app.services.apple_verification import AppleVerificationService, AppleVerificationError
from app.config.iap import PRODUCT_CONFIG

logger = logging.getLogger("prepassist.iap")
router = APIRouter(tags=["in-app-purchase"])

class IAPVerifyRequest(BaseModel):
    productId: str
    transactionId: str
    originalTransactionId: str
    purchaseToken: str
    purchaseDate: Optional[str] = None
    environment: Optional[str] = None
    platform: Optional[str] = "ios"


class AppleServerNotification(BaseModel):
    signedPayload: str


@router.post("/iap/verify")
async def verify_iap(payload: IAPVerifyRequest, user: CurrentUser = Depends(get_current_user)):
    """
    Verify client's Apple transaction receipt, fetch product configuration,
    and update user entitlements in Firestore securely.
    """
    if not db:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Firestore database client not initialized."
        )

    logger.info(f"[IAP-Backend] Starting IAP verification for user: {user.uid}, transactionId: {payload.transactionId}")

    # 1. Prevent duplicate transactions / replay attacks
    payment_doc_ref = db.collection("payments").document(payload.transactionId)
    payment_doc = payment_doc_ref.get()
    
    if payment_doc.exists:
        payment_data = payment_doc.to_dict()
        if payment_data.get("status") == "SUCCESS":
            logger.info(f"[IAP-Backend] Transaction {payload.transactionId} already verified and active. Skipping updates.")
            return {"status": "SUCCESS", "message": "Transaction already verified.", "productId": payment_data.get("productId")}

    # 2. Contact Apple Server to verify receipt
    verifier = AppleVerificationService()
    try:
        verification_response = await verifier.verify_receipt(payload.purchaseToken)
        verified_tx = verifier.extract_transaction(verification_response, payload.transactionId)
    except AppleVerificationError as e:
        logger.error(f"[IAP-Backend] Apple verification error: {e}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # 3. Retrieve configuration (Never trust product_id sent directly from client)
    verified_product_id = verified_tx.get("productId")
    if verified_product_id not in PRODUCT_CONFIG:
        logger.error(f"[IAP-Backend] Verified product ID '{verified_product_id}' is not in config.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Product ID '{verified_product_id}' is not configured on this server."
        )

    config = PRODUCT_CONFIG[verified_product_id]
    logger.info(f"[IAP-Backend] Verified Product configuration: {config}")

    # 4. Perform Firebase updates
    user_ref = db.collection("users").document(user.uid)
    update_payload = {}
    
    credits_to_add = config.get("credits", 0)

    if config.get("is_subscription"):
        update_payload.update({
            "tier": config.get("tier"),
            "subscription": config.get("subscription"),
            "provider": "apple",
            "status": "active"
        })
        if config.get("cloudVault"):
            update_payload.update({
                "cloudVault": True,
                "hasCloudNotes": True
            })
    
    if credits_to_add > 0:
        # Import firestore to use Increment
        from google.cloud import firestore
        update_payload.update({
            "credits": firestore.Increment(credits_to_add)
        })

    # Execute Firestore user update
    logger.info(f"[IAP-Backend] Updating user entitlements in Firestore: {update_payload}")
    user_ref.set(update_payload, merge=True)

    # 5. Log complete transaction history in payments collection
    purchase_date_str = verified_tx.get("purchaseDate")
    expiry_date_str = verified_tx.get("expiryDate")

    payment_record = {
        "userId": user.uid,
        "transactionId": verified_tx.get("transactionId"),
        "originalTransactionId": verified_tx.get("originalTransactionId"),
        "productId": verified_product_id,
        "platform": "ios",
        "provider": "apple",
        "environment": verified_tx.get("environment", "Production"),
        "purchaseDate": purchase_date_str,
        "expiryDate": expiry_date_str,
        "status": "ACTIVE",
        "amount": config.get("amount", 0.0),
        "currency": config.get("currency", "INR"),
        "credits": credits_to_add,
        "verifiedAt": datetime.utcnow().isoformat() + "Z"
    }

    logger.info(f"[IAP-Backend] Saving transaction record to payments collection: {payment_record}")
    payment_doc_ref.set(payment_record)

    return {
        "status": "SUCCESS",
        "productId": verified_product_id,
        "creditsAdded": credits_to_add,
        "transactionId": verified_tx.get("transactionId"),
        "amount": config.get("amount", 0.0)
    }


@router.post("/iap/apple-notification-v2")
async def apple_notification_v2(payload: AppleServerNotification):
    """
    Handle App Store Server Notifications V2 webhook.
    Processes subscription renewals, cancellations, refunds, grace periods, and expirations server-to-server.
    """
    if not db:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Firestore database client not initialized."
        )

    try:
        # Decode signed payload without signature verification (using PyJWT)
        decoded_payload = jwt.decode(payload.signedPayload, options={"verify_signature": False})
        notification_type = decoded_payload.get("notificationType")
        subtype = decoded_payload.get("subtype")
        
        logger.info(f"[IAP-Webhook] Received notification type: {notification_type}, subtype: {subtype}")

        data = decoded_payload.get("data", {})
        signed_transaction_info = data.get("signedTransactionInfo")
        
        if not signed_transaction_info:
            logger.error("[IAP-Webhook] Missing signedTransactionInfo in notification payload.")
            return {"status": "SKIPPED", "message": "No transaction info"}

        # Decode transaction details
        tx_info = jwt.decode(signed_transaction_info, options={"verify_signature": False})
        
        transaction_id = tx_info.get("transactionId")
        original_transaction_id = tx_info.get("originalTransactionId")
        product_id = tx_info.get("productId")
        expires_date_ms = tx_info.get("expiresDate")
        
        logger.info(f"[IAP-Webhook] Notification Transaction details: ID: {transaction_id}, OrigID: {original_transaction_id}, Product: {product_id}")

        # Find matching user by originalTransactionId in payments collection
        payments_ref = db.collection("payments")
        query = payments_ref.where("originalTransactionId", "==", original_transaction_id).limit(1)
        docs = query.get()
        
        if not docs:
            logger.warn(f"[IAP-Webhook] No payment history found matching originalTransactionId: {original_transaction_id}. Cannot resolve user ID.")
            return {"status": "SKIPPED", "message": "User not found for transaction"}

        payment_data = docs[0].to_dict()
        user_id = payment_data.get("userId")
        logger.info(f"[IAP-Webhook] Resolved user ID: {user_id} from payment history.")

        user_ref = db.collection("users").document(user_id)
        
        # Handle notification types
        if notification_type in ["EXPIRED", "REVOKE", "GRACE_PERIOD_EXPIRED"]:
            # Handle subscription expiration / refund / cancellation
            expiry_payload = {
                "subscription": None,
                "tier": "free",
                "status": "expired" if notification_type != "REVOKE" else "revoked"
            }
            if product_id == "com.prepassist.cloudvault.monthly":
                expiry_payload.update({
                    "cloudVault": False,
                    "hasCloudNotes": False
                })
                
            logger.info(f"[IAP-Webhook] Updating user {user_id} to EXPIRED/REVOKED status: {expiry_payload}")
            user_ref.set(expiry_payload, merge=True)

            # Update payment transaction status in database
            payment_ref = db.collection("payments").document(transaction_id)
            payment_ref.set({
                "status": "EXPIRED" if notification_type != "REVOKE" else "REVOKED",
                "expiryDate": datetime.utcfromtimestamp(expires_date_ms/1000).isoformat() + "Z" if expires_date_ms else None,
                "updatedAt": datetime.utcnow().isoformat() + "Z"
            }, merge=True)

        elif notification_type in ["DID_RENEW", "SUBSCRIBED"]:
            # Handle renewals or resubscription
            if product_id not in PRODUCT_CONFIG:
                logger.error(f"[IAP-Webhook] Webhook verified product ID '{product_id}' is not in config.")
                return {"status": "ERROR", "message": "Product config not found"}

            config = PRODUCT_CONFIG[product_id]
            
            # Check if this specific renewal transaction was already verified
            payment_ref = db.collection("payments").document(transaction_id)
            if not payment_ref.get().exists:
                # New renewal transaction, let's write transaction log and grant credits
                credits_to_add = config.get("credits", 0)
                
                user_payload = {
                    "tier": config.get("tier"),
                    "subscription": config.get("subscription"),
                    "provider": "apple",
                    "status": "active"
                }
                
                if config.get("cloudVault"):
                    user_payload.update({
                        "cloudVault": True,
                        "hasCloudNotes": True
                    })

                if credits_to_add > 0:
                    from google.cloud import firestore
                    user_payload.update({
                        "credits": firestore.Increment(credits_to_add)
                    })

                logger.info(f"[IAP-Webhook] Updating user {user_id} for renewal: {user_payload}")
                user_ref.set(user_payload, merge=True)

                # Log new payment record for renewal
                expiry_date = datetime.utcfromtimestamp(expires_date_ms/1000).isoformat() + "Z" if expires_date_ms else None
                payment_record = {
                    "userId": user_id,
                    "transactionId": transaction_id,
                    "originalTransactionId": original_transaction_id,
                    "productId": product_id,
                    "platform": "ios",
                    "provider": "apple",
                    "environment": payment_data.get("environment", "Production"),
                    "purchaseDate": datetime.utcnow().isoformat() + "Z", # Approximated
                    "expiryDate": expiry_date,
                    "status": "ACTIVE",
                    "amount": config.get("amount", 0.0),
                    "currency": config.get("currency", "INR"),
                    "credits": credits_to_add,
                    "verifiedAt": datetime.utcnow().isoformat() + "Z"
                }
                payment_ref.set(payment_record)
                logger.info(f"[IAP-Webhook] Logged renewal transaction: {transaction_id}")
            else:
                logger.info(f"[IAP-Webhook] Renewal transaction {transaction_id} already logged. Skipping updates.")

        return {"status": "SUCCESS"}

    except Exception as e:
        logger.error(f"[IAP-Webhook] Error processing App Store server notification: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Webhook processing error: {str(e)}"
        )

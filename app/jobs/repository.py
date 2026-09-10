from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from app.firebase.firestore import db
from app.firebase.collections import JOBS
from app.observability.logger import logger


class JobRepository:

    @staticmethod
    def collection():
        return db.collection(JOBS)

    @staticmethod
    def document(job_id: str):
        return JobRepository.collection().document(job_id)

    @staticmethod
    def create(job_id: str, data: Dict[str, Any]):
        now = datetime.now(timezone.utc)
        record = dict(data)
        if "created_at" not in record:
            record["created_at"] = now
        record["updated_at"] = now
        try:
            JobRepository.document(job_id).set(record, merge=True)
        except Exception as e:
            logger.error(f"[JobRepository] Failed to create job {job_id} in Firestore: {e}")

    @staticmethod
    def update(job_id: str, data: Dict[str, Any]):
        record = dict(data)
        record["updated_at"] = datetime.now(timezone.utc)
        try:
            JobRepository.document(job_id).set(record, merge=True)
        except Exception as e:
            logger.error(f"[JobRepository] Failed to update job {job_id} in Firestore: {e}")

    @staticmethod
    def get(job_id: str) -> Optional[Dict[str, Any]]:
        try:
            doc = JobRepository.document(job_id).get()
            if doc.exists:
                return doc.to_dict()
        except Exception as e:
            logger.warning(f"[JobRepository] Failed to fetch job {job_id} from Firestore: {e}")
        return None

    @staticmethod
    def get_pending_jobs() -> List[Dict[str, Any]]:
        """
        Retrieves jobs from Firestore that were queued or running when the server restarted.
        """
        pending = []
        try:
            try:
                from google.cloud.firestore import FieldFilter
                queued_docs = JobRepository.collection().where(filter=FieldFilter("status", "==", "queued")).stream()
                running_docs = JobRepository.collection().where(filter=FieldFilter("status", "==", "running")).stream()
            except Exception:
                queued_docs = JobRepository.collection().where("status", "==", "queued").stream()
                running_docs = JobRepository.collection().where("status", "==", "running").stream()

            seen_ids = set()
            for d in queued_docs:
                data = d.to_dict()
                if data and "id" in data and data["id"] not in seen_ids:
                    seen_ids.add(data["id"])
                    pending.append(data)

            for d in running_docs:
                data = d.to_dict()
                if data and "id" in data and data["id"] not in seen_ids:
                    seen_ids.add(data["id"])
                    pending.append(data)
        except Exception as e:
            logger.warning(f"[JobRepository] Failed to fetch pending jobs from Firestore: {e}")
        return pending

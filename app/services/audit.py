from sqlalchemy.orm import Session

from app.models import AuditLog, User


def audit(db: Session, user: User | None, action: str, object_type: str, object_id: int | None,
          investigation_id: int | None = None, **detail) -> None:
    db.add(AuditLog(user_id=user.id if user else None, action=action, object_type=object_type,
                    object_id=object_id, investigation_id=investigation_id, detail=detail))

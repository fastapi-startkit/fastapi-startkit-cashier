from fastapi_startkit.masoniteorm.models import Model

from fastapi_startkit_cashier import Billable


class User(Billable, Model):
    __table__ = "users"
    __fillable__ = [
        "name",
        "email",
        "stripe_id",
        "pm_type",
        "pm_last_four",
        "trial_ends_at",
    ]


__all__ = ["User"]

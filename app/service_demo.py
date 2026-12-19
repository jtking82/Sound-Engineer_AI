"""A made-up plan for trying the dashboard without a Planning Center token."""

from __future__ import annotations

from datetime import datetime, timedelta

from planning_center.models import ServiceOrder, ServiceRow


def demo_order() -> ServiceOrder:
    start = datetime.now().astimezone().replace(hour=10, minute=0, second=0, microsecond=0)
    rows = (
        ServiceRow("d1", "Pre-Service", "PRE-SERVICE LOOP", "item"),
        ServiceRow("d2", "Pre-Service", "VIDEO COUNTDOWN", "media"),
        ServiceRow("d3", "WORSHIP SET", "Song One", "song", "G"),
        ServiceRow("d4", "WORSHIP SET", "Song Two", "song", "C", "D"),
        ServiceRow("d5", "WORSHIP SET", "Song Three", "song", "A"),
        ServiceRow("d6", "MESSAGE", "Bumper", "media"),
        ServiceRow("d7", "MESSAGE", "MESSAGE", "item"),
        ServiceRow("d8", "RESPONSE TIME", "Song Four", "song", "E"),
        ServiceRow("d9", "RESPONSE TIME", "BACK END HOST", "item"),
        ServiceRow("d10", "Post-Service", "BAND OUTRO", "item"),
        ServiceRow("d11", "Post-Service", "POST-SERVICE LOOP", "item"),
    )
    return ServiceOrder(
        plan_id="demo",
        plan_title="Demo Service",
        series_title="Sample Series",
        service_times=((start, start + timedelta(hours=1)),),
        rows=rows,
    )

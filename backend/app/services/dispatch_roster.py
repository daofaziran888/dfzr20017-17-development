"""巡演签派清册别名模块：dispatch_roster 与 tour_dispatch 是同一份清册。"""
from app.services.tour_dispatch import TourDispatchService

DispatchRosterService = TourDispatchService

__all__ = ["TourDispatchService", "DispatchRosterService"]

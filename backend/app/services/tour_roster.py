"""巡演签派清册别名模块：tour_roster 与 tour_dispatch 是同一份清册。"""
from app.services.tour_dispatch import TourDispatchService

TourRosterService = TourDispatchService
TourRegistryService = TourDispatchService
TourDispatchRosterService = TourDispatchService

__all__ = ["TourDispatchService", "TourRosterService", "TourRegistryService",
           "TourDispatchRosterService"]

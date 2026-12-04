"""巡演签派清册别名模块：tour_registry 与 tour_dispatch 是同一份清册。"""
from app.services.tour_dispatch import TourDispatchService

TourRegistryService = TourDispatchService
TourRosterService = TourDispatchService

__all__ = ["TourDispatchService", "TourRegistryService", "TourRosterService"]

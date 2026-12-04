"""巡演签派清册别名模块：tour_schedule 与 tour_dispatch 是同一份清册。"""
from app.services.tour_dispatch import TourDispatchService

TourScheduleService = TourDispatchService
TourDispatchServiceAlias = TourDispatchService

__all__ = ["TourDispatchService", "TourScheduleService"]

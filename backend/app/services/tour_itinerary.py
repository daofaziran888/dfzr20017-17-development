"""巡演签派清册别名模块：tour_itinerary 与 tour_dispatch 是同一份清册。"""
from app.services.tour_dispatch import TourDispatchService

TourItineraryService = TourDispatchService

__all__ = ["TourDispatchService", "TourItineraryService"]

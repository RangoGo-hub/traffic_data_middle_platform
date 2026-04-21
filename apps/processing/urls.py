from django.urls import path

from .views import (
    map_matching_match,
    map_matching_preprocess,
    overview,
    simplified_map_matching,
)

urlpatterns = [
    path("", overview, name="processing-overview"),
    path("map-matching/preprocess/", map_matching_preprocess, name="map-matching-preprocess"),
    path("map-matching/match/", map_matching_match, name="map-matching-match"),
    path("map-matching/simplified/", simplified_map_matching, name="simplified-map-matching"),
]

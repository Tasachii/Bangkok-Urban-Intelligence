select transit_feature_key
from {{ ref('fct_transit_accessibility') }}
where radius_m != 800
   or poi_count < 0
   or healthcare_count < 0
   or education_count < 0
   or food_count < 0
   or shopping_count < 0
   or public_service_count < 0
   or recreation_count < 0
   or poi_count is distinct from (healthcare_count + education_count + food_count
       + shopping_count + public_service_count + recreation_count)
   or (poi_count = 0) is distinct from (nearest_poi_distance_m is null)
   or nearest_poi_distance_m < 0
   or nearest_poi_distance_m > radius_m

select feature_key
from {{ ref('stg_osm_features') }}
where latitude not between 13.73 and 13.76
   or longitude not between 100.50 and 100.53

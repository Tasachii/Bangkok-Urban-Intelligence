select count(*) as row_count
from {{ ref('stg_osm_features') }}
having count(*) filter (where feature_type = 'transit') = 0
    or count(*) filter (where feature_type = 'poi') = 0

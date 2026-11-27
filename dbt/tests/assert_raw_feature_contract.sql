select feature_key
from {{ source('raw', 'osm_features') }}
where feature_key != 'osm:' || osm_type || ':' || osm_id::text
   or osm_id <= 0
   or jsonb_typeof(tags) != 'object'
   or not ((feature_type = 'transit' and category = 'public_transport')
        or (feature_type = 'poi' and category in (
            'healthcare', 'education', 'food', 'shopping', 'public_service', 'recreation')))

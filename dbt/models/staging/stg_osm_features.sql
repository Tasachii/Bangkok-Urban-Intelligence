select
    feature_key,
    osm_type,
    osm_id,
    feature_type,
    category,
    name,
    latitude,
    longitude,
    tags,
    geom,
    geom::geography as geography,
    loaded_at,
    batch_id
from {{ source('raw', 'osm_features') }}
where feature_type in ('transit', 'poi')

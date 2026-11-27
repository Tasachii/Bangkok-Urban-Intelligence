with transit as (
    select feature_key from {{ ref('stg_osm_features') }} where feature_type = 'transit'
), mart as (
    select transit_feature_key from {{ ref('fct_transit_accessibility') }}
)
select transit.feature_key, mart.transit_feature_key
from transit full outer join mart on transit.feature_key = mart.transit_feature_key
where transit.feature_key is null or mart.transit_feature_key is null

select feature_key
from {{ ref('stg_osm_features') }}
where not ST_IsValid(geom) or ST_SRID(geom) != 4326 or ST_IsEmpty(geom)
   or ST_X(geom) is distinct from longitude or ST_Y(geom) is distinct from latitude

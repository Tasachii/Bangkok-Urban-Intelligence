select p.feature_key as poi_key, p.district_id, p.batch_id,
       exists (
           select 1 from {{ ref('stg_feature_assignment') }} t
           where t.feature_type = 'transit' and t.status = 'assigned'
             and ST_DWithin(p.geog, t.geog, 800.01)
             and ST_Distance(p.geog, t.geog) <= 800
       ) as within_800m_of_transit
from {{ ref('stg_feature_assignment') }} p
where p.feature_type = 'poi' and p.status = 'assigned'

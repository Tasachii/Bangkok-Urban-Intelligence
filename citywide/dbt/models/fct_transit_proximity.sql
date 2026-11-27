-- Nearby features may be in a different district; the metric uses the full district union.
select t.feature_key as transit_key, t.district_id, t.batch_id,
       count(p.feature_key)::integer as poi_count,
       min(ST_Distance(t.geog, p.geog)) as nearest_poi_m
from {{ ref('stg_feature_assignment') }} t
left join {{ ref('stg_feature_assignment') }} p
  on p.feature_type = 'poi' and p.status = 'assigned'
 and ST_DWithin(t.geog, p.geog, 800.01)
 and ST_Distance(t.geog, p.geog) <= 800
where t.feature_type = 'transit' and t.status = 'assigned'
group by t.feature_key, t.district_id, t.batch_id

-- An independent bounded all-pairs check on 30 deterministic transit features.
with sample as materialized (
    select feature_key,geog from {{ ref('stg_feature_assignment') }}
    where status='assigned' and feature_type='transit' order by feature_key limit 30
), expected as (
    select t.feature_key as transit_key,count(p.feature_key)::integer as poi_count,
           min(ST_Distance(t.geog,p.geog)) as nearest_poi_m
    from sample t left join {{ ref('stg_feature_assignment') }} p
      on p.status='assigned' and p.feature_type='poi' and ST_Distance(t.geog,p.geog)<=800
    group by t.feature_key
), actual as (select transit_key,poi_count,nearest_poi_m from {{ ref('fct_transit_proximity') }} where transit_key in (select feature_key from sample))
(select * from expected except all select * from actual)
union all
(select * from actual except all select * from expected)

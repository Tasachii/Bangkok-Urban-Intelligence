with expected as (
  select d.relation_id as district_id,
    count(f.feature_key) filter(where f.feature_type='transit') as transit_count,
    count(f.feature_key) filter(where f.feature_type='poi') as poi_count,
    count(f.feature_key) filter(where f.category='healthcare') as healthcare_count,
    count(f.feature_key) filter(where f.category='education') as education_count,
    count(f.feature_key) filter(where f.category='food') as food_count,
    count(f.feature_key) filter(where f.category='shopping') as shopping_count,
    count(f.feature_key) filter(where f.category='public_service') as public_service_count,
    count(f.feature_key) filter(where f.category='recreation') as recreation_count
  from {{ source('citywide_raw','districts') }} d
  left join {{ ref('stg_feature_assignment') }} f on f.district_id=d.relation_id and f.status='assigned'
  group by d.relation_id
), actual as (select district_id,transit_count,poi_count,healthcare_count,education_count,food_count,shopping_count,public_service_count,recreation_count from {{ ref('fct_district_summary') }})
(select * from expected except all select * from actual)
union all
(select * from actual except all select * from expected)

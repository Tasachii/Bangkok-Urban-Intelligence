with expected as (select feature_key,status from {{ ref('stg_feature_assignment') }} where status != 'assigned'),
actual as (select feature_key,status from {{ ref('quarantined_features') }})
(select * from expected except all select * from actual)
union all
(select * from actual except all select * from expected)

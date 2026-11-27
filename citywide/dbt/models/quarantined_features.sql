select feature_key, feature_type, category, name, latitude, longitude, status, batch_id
from {{ ref('stg_feature_assignment') }}
where status != 'assigned'

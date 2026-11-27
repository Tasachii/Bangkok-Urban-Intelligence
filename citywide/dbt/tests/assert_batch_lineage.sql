with batch as (select distinct batch_id from {{ source('citywide_raw','city_boundary') }}),
manifest as (select b.batch_id,b.manifest from {{ source('citywide_raw','batches') }} b join batch using(batch_id))
select 'invalid batch' as issue where (select count(*) from manifest)!=1
union all
select 'invalid source' from manifest where manifest->'source'->>'license'!='ODbL-1.0'
   or manifest->'source'->>'upstream_timestamp_utc' is null
   or (manifest->>'feature_count')::bigint!=(select count(*) from {{ source('citywide_raw','features') }})
union all
select 'feature lineage mismatch' from {{ source('citywide_raw','features') }} f where f.batch_id not in(select batch_id from batch)
union all
select 'district lineage mismatch' from {{ source('citywide_raw','districts') }} d where d.batch_id not in(select batch_id from batch)
union all
select 'summary lineage mismatch' from {{ ref('fct_district_summary') }} d where d.batch_id not in(select batch_id from batch)

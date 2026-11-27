with current_batch as (
    select batch_id, count(*) as row_count
    from {{ source('raw', 'osm_features') }} group by batch_id
), invalid_batch as (
    select c.batch_id
    from current_batch c left join {{ source('raw', 'ingestion_batches') }} b using (batch_id)
    where b.batch_id is null or c.row_count is distinct from (b.manifest->>'accepted_count')::bigint
       or (select count(*) from current_batch) != 1
)
select batch_id from invalid_batch
union all
select m.batch_id from {{ ref('fct_transit_accessibility') }} m
join {{ ref('stg_osm_features') }} r on m.transit_feature_key = r.feature_key
where m.batch_id is distinct from r.batch_id

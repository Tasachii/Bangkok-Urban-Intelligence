with c as (select geom, batch_id from {{ source('citywide_raw','city_boundary') }}),
     d as (select * from {{ source('citywide_raw','districts') }})
select 'city_or_district_count' as issue where (select count(*) from c) != 1 or (select count(*) from d) != 50
union all
select 'invalid district' from d
where not ST_IsValid(geom) or ST_IsEmpty(geom) or ST_SRID(geom) != 4326
union all
select 'district outside city' from d cross join c
where ST_Area(ST_Difference(ST_Transform(d.geom,32647), ST_Transform(c.geom,32647))) > 1
union all
select 'district overlap' from d a join d b on a.relation_id < b.relation_id and ST_Intersects(a.geom,b.geom)
where ST_Area(ST_Intersection(ST_Transform(a.geom,32647),ST_Transform(b.geom,32647))) > 1

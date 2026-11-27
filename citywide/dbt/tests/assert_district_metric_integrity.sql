with t as (select district_id,sum(poi_count) as pairs,count(*) filter(where poi_count>0) as with_poi from {{ ref('fct_transit_proximity') }} group by district_id),
p as (select district_id,count(*) filter(where within_800m_of_transit) as near_transit from {{ ref('fct_poi_coverage') }} group by district_id)
select d.district_id from {{ ref('fct_district_summary') }} d
left join t on d.district_id=t.district_id left join p on d.district_id=p.district_id
where d.area_km2<=0 or d.poi_count != d.healthcare_count+d.education_count+d.food_count+d.shopping_count+d.public_service_count+d.recreation_count
   or d.transit_poi_pairs is distinct from coalesce(t.pairs,0)
   or d.transit_with_poi_count is distinct from coalesce(t.with_poi,0)
   or d.poi_near_transit_count is distinct from coalesce(p.near_transit,0)
   or d.poi_near_transit_count>d.poi_count or d.transit_with_poi_count>d.transit_count
   or d.poi_near_transit_pct not between 0 and 100

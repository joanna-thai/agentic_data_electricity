-- DUALLOC is versioned. Within each monthly snapshot keep the latest effective version
-- per (DUID, GENSETID) that was in force by the end of that month.
with src as (
    select
        snapshot_month,
        duid,
        gensetid,
        strptime(effectivedate, '%Y/%m/%d %H:%M:%S') as effective_date,
        try_cast(versionno as integer) as version_no
    from {{ source('nemweb', 'dualloc') }}
),

latest_effective as (
    select
        snapshot_month,
        duid,
        max(effective_date) as effective_date
    from src
    where effective_date < strptime(snapshot_month || '-01', '%Y-%m-%d') + interval 1 month
    group by all
)

select
    src.snapshot_month,
    src.duid,
    src.gensetid
from src
inner join latest_effective as le
    on
        src.snapshot_month = le.snapshot_month
        and src.duid = le.duid
        and src.effective_date = le.effective_date
qualify src.version_no = max(src.version_no) over (partition by src.snapshot_month, src.duid)

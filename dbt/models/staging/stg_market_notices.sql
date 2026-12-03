-- AEMO market notices. The archive stores the REASON body base64-encoded.
select distinct on (notice_id)
    try_cast(noticeid as bigint) as notice_id,
    strptime(effectivedate, '%Y/%m/%d %H:%M:%S') as effective_at,
    typeid as notice_type_id,
    noticetype as notice_category,
    externalreference as headline,
    replace(try(decode(from_base64(reason))), chr(13), '') as body
from {{ source('nemweb', 'marketnoticedata') }}
order by notice_id asc, lastchanged desc

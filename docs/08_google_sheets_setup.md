# Google Sheets Setup

Создайте Google Sheet с 3 вкладками:

1. `brief_index`
2. `variant_manifest`
3. `ab_experiments`

## Sheet: brief_index columns

`video_id,publish_date,topic,audience,promise,primary_concept,backup_concept,status`

## Sheet: variant_manifest columns

`variant_id,video_id,concept_id,emotion_type,text_overlay,generator,editor,file_path,created_at`

## Sheet: ab_experiments columns

`experiment_id,video_id,variant_a,variant_b,variant_c,start_ts,end_ts,winner,watch_time_share,ctr_48h,avd_48h,retention_30s,decision_reason`

## Suggested formulas

- `CTR_48h` (если есть clicks/impressions): `=IFERROR(clicks/impressions, "")`
- `% drop vs baseline AVD`: `=IFERROR((avd_48h-baseline_avd_48h)/baseline_avd_48h, "")`
- `% drop vs baseline retention`: `=IFERROR((retention_30s-baseline_retention_30s)/baseline_retention_30s, "")`

## Data integrity

- Включить Data Validation для колонок `winner` (`A|B|C|none`) и `decision_reason` (`winner|iterate|kill`)

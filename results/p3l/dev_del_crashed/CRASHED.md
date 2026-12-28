# Crashed run (not analysed)

`dev2.py del` crashed at user del-02, method `sem`, with `AttributeError: 'NoneType' object has no attribute
'lineage_id'` (09:28:51, after 334 requests; AC power throughout). The similarity layer, while forgetting the first
target, had already deleted another target's memory, so the runner's lookup of that target's *active* memory
returned nothing. The runner now finds the target lineage whatever its status and records
`already_deleted_by_earlier_cascade`. A crash also now marks the run `aborted` (this run's status.json says
`complete` only because the old runner marked any run that ended without a guard event complete). The whole
deletion experiment was rerun from scratch as `results/p3l/dev_del`; nothing from this directory is pooled.

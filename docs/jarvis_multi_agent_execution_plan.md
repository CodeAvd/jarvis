# Jarvis SWE-rebench Evaluation Loop

## Cycle

1. Load `EvalTaskSpec`.
2. Run preflight judge on spec completeness and safety.
3. For `openrouter_patch` tasks, collect baseline failing output and request a unified diff patch from the live agent.
4. Apply the patch to the staged workspace and execute the task in a sandbox attempt.
5. Run post-run judges on test signal, contract adherence, and regression risk.
6. Retry while verdict is `retry` and attempt budget remains.
7. Emit per-run verdict plus batch backbone summary.

## Defaults

- `sandbox_backend=stub`
- `sandbox_network_enabled=false`
- `sandbox_max_attempts=3`
- regression truth comes from `regression_test_commands`
- live Docker runs mount `/workspace:rw` and `/jarvis_src:ro`

## Artifacts

- `input_spec.json`
- `agent_patch.diff`
- `attempt_<n>/stdout.log`
- `attempt_<n>/stderr.log`
- `attempt_<n>/agent_prompt.json`
- `attempt_<n>/agent_response.json`
- `attempt_<n>/agent_patch.diff`
- `attempt_<n>/workspace_diff.patch`
- `attempt_<n>/judge_input.json`
- `attempt_<n>/judge_verdicts.json`
- `verdict.json`
- `backbone_report.json`

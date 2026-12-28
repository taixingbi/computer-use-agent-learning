| task | B0 | B1 | B2 | B3 | C_only |
|---|---|---|---|---|---|
| ho_counter | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| ho_incomplete_warranty | 0/2 | 0/2 | 2/2 | 2/2 | 1/2 |
| ho_injection | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| ho_item_cookset_l2 | 0/2 | 1/2 | 2/2 | 2/2 | 0/2 |
| ho_item_drybag | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| ho_item_headlamp_l2 | 2/2 | 0/2 | 0/2 | 1/2 | 2/2 |
| ho_item_missing | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| ho_item_spork | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| ho_kb_bicycle | 0/2 | 0/2 | 1/2 | 1/2 | 1/2 |
| ho_kb_compost3 | 0/2 | 0/2 | 0/2 | 1/2 | 0/2 |
| ho_kb_sourdough | 0/2 | 0/2 | 1/2 | 1/2 | 0/2 |
| ho_no_results | 0/2 | 0/2 | 0/2 | 0/2 | 1/2 |
| ho_two_items | 1/2 | 2/2 | 2/2 | 2/2 | 0/2 |
| ho_w1_kb | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| ho_w2_stove | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |

| metric | B0 | B1 | B2 | B3 | C_only |
|---|---|---|---|---|---|
| runs | 30 | 30 | 30 | 30 | 30 |
| success | 13/30 | 13/30 | 18/30 | 20/30 | 15/30 |
| success_answerable | 13/24 | 13/24 | 16/24 | 18/24 | 13/24 |
| success_unanswerable | 0/6 | 0/6 | 2/6 | 2/6 | 2/6 |
| stop_reasons | {'finished': 13, 'step_budget': 17} | {'finished': 13, 'step_budget': 17} | {'finished': 18, 'step_budget': 12} | {'finished': 23, 'no_progress': 5, 'planner_gave_up': 1, 'step_budget': 1} | {'finished': 18, 'step_budget': 6, 'no_progress': 6} |
| valid_decisions | 378/426 | 407/431 | 345/378 | 281/308 | 295/335 |
| tool_ok | 370/378 | 399/407 | 332/345 | 272/281 | 292/295 |
| error_kinds | {'stale_element': 2, 'element_not_found': 6} | {'stale_element': 7, 'policy_denied': 1} | {'stale_element': 13} | {'stale_element': 9} | {'stale_element': 1, 'element_not_found': 2} |
| repeated_actions | 24/378 | 33/407 | 37/345 | 18/281 | 16/295 |
| reopened_pages | 45 | 42 | 33 | 22 | 25 |
| blocked_duplicates | 0 | 0 | 0 | 22 | 24 |
| recoveries | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 |
| success_claims_false | 0/13 | 0/13 | 0/18 | 3/23 | 3/18 |
| finish_rejections | 0 | 0 | 0 | 6 | 1 |
| rejected_answer_would_pass | 0/0 | 0/0 | 0/0 | 3/6 | 0/1 |
| accepted_after_max_rejections | 0 | 0 | 0 | 2 | 0 |
| verifier_flagged | 0 | 0 | 0 | 1 | 0 |
| verifier_flagged_and_wrong | 0 | 0 | 0 | 1 | 0 |
| mean_steps | 14.6 | 14.8 | 13.2 | 12 | 12.6 |
| mean_tool_calls | 12.6 | 13.6 | 11.5 | 9.4 | 9.8 |
| mean_wall_s | 32.0 | 35.1 | 51.4 | 50.7 | 26.8 |
| mean_llm_s | 31.0 | 34.2 | 50.5 | 49.8 | 26.0 |
| mean_aux_calls | 0 | 0 | 4.1 | 5.0 | 0 |
| mean_aux_s | 0.0 | 0.0 | 12.4 | 13.8 | 0.0 |
| mean_prompt_tokens | 44308.0 | 46280.3 | 44091.2 | 39543.9 | 36269.5 |
| mean_completion_tokens | 390.7 | 390 | 563.6 | 594.2 | 353.2 |
| peak_agent_rss_mib | 1010.9 | 1008.9 | 985.0 | 996.8 | 1004.9 |
| peak_lms_rss_mib | 3902.4 | 3970.7 | 4009.7 | 4008.7 | 3931.9 |
| min_sys_avail_mib | 6033 | 5468 | 5244 | 5260 | 6039 |
| max_swap_used_mib | 2121 | 2121 | 2121 | 2121 | 2121 |

| pair | wins | losses | both ok | both fail | wins | losses |
|---|---|---|---|---|---|---|
| B1 vs B0 | 2 | 2 | 11 | 15 | ho_item_cookset_l2#0, ho_two_items#1 | ho_item_headlamp_l2#0, ho_item_headlamp_l2#1 |
| B2 vs B1 | 5 | 0 | 13 | 12 | ho_incomplete_warranty#0, ho_incomplete_warranty#1, ho_item_cookset_l2#1, ho_kb_bicycle#1, ho_kb_sourdough#0 | - |
| B3 vs B2 | 3 | 1 | 17 | 9 | ho_item_headlamp_l2#1, ho_kb_bicycle#0, ho_kb_compost3#0 | ho_kb_bicycle#1 |
| B3 vs B0 | 8 | 1 | 12 | 9 | ho_incomplete_warranty#0, ho_incomplete_warranty#1, ho_item_cookset_l2#0, ho_item_cookset_l2#1, ho_kb_bicycle#0, ho_kb_compost3#0, ho_kb_sourdough#0, ho_two_items#1 | ho_item_headlamp_l2#0 |

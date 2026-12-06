# Variation evidence

Selected 9 of 18 candidates (requested 9). Coverage: 9/10 subsystems, 6/7 change kinds, 6/6 surfaces.

## Selected tasks (variation grid)

| # | Title | Subsystem | Change kind | Surface | Files |
|---|---|---|---|---|---|
| 1 | Support category grouping metadata on CompletionItem | completion | validation_rule | environment | `src/click/shell_completion.py` |
| 2 | Support hide_input_char in prompt for custom password masking | termui | output_format | interactive_prompt | `src/click/termui.py`, `src/click/core.py` |
| 3 | Add echo_table utility function for aligned tabular output | utils | new_api | python_api | `src/click/utils.py`, `src/click/__init__.py` |
| 4 | Support command aliases for subcommands in Group | commands | new_attribute | cli_parsing | `src/click/core.py`, `src/click/decorators.py` |
| 5 | Support priority ordering in Context.call_on_close | context | cross_param_interaction | python_api | `src/click/core.py` |
| 6 | Add Duration parameter type for parsing time spans into timedelta | types | new_param_type | cli_parsing | `src/click/types.py`, `src/click/__init__.py` |
| 7 | Support explicit prompt responses list in CliRunner.invoke | testing | new_api | test_harness | `src/click/testing.py` |
| 8 | Support section headings for option groups in help text | help | output_format | help_text | `src/click/core.py`, `src/click/formatting.py` |
| 9 | Support min_args and max_args validation on variadic Argument | arguments | validation_rule | cli_parsing | `src/click/core.py` |

## Pairwise distance

Min 0.733, mean 0.930 over 36 pairs (distance = 0.5 x axis difference + 0.3 x text difference + 0.2 x file difference; 1.0 = nothing shared).

| A | B | Distance | Shared axes | Text cosine | File Jaccard |
|---|---|---|---|---|---|
| shell-completion-grouping | prompt-mask-char | 1.000 | 0 | 0.000 | 0.000 |
| shell-completion-grouping | echo-table-formatting | 0.994 | 0 | 0.020 | 0.000 |
| shell-completion-grouping | command-aliases | 0.971 | 0 | 0.096 | 0.000 |
| shell-completion-grouping | context-cleanup-callbacks | 0.998 | 0 | 0.007 | 0.000 |
| shell-completion-grouping | duration-param-type | 0.994 | 0 | 0.021 | 0.000 |
| shell-completion-grouping | cli-runner-prompt-input | 0.998 | 0 | 0.008 | 0.000 |
| shell-completion-grouping | help-option-groups | 0.984 | 0 | 0.053 | 0.000 |
| shell-completion-grouping | argument-nargs-bounds | 0.831 | 1 | 0.007 | 0.000 |
| prompt-mask-char | echo-table-formatting | 0.998 | 0 | 0.007 | 0.000 |
| prompt-mask-char | command-aliases | 0.933 | 0 | 0.000 | 0.333 |
| prompt-mask-char | context-cleanup-callbacks | 0.898 | 0 | 0.006 | 0.500 |
| prompt-mask-char | duration-param-type | 0.994 | 0 | 0.021 | 0.000 |
| prompt-mask-char | cli-runner-prompt-input | 0.934 | 0 | 0.219 | 0.000 |
| prompt-mask-char | help-option-groups | 0.756 | 1 | 0.035 | 0.333 |
| prompt-mask-char | argument-nargs-bounds | 0.897 | 0 | 0.011 | 0.500 |
| echo-table-formatting | command-aliases | 0.990 | 0 | 0.033 | 0.000 |
| echo-table-formatting | context-cleanup-callbacks | 0.833 | 1 | 0.000 | 0.000 |
| echo-table-formatting | duration-param-type | 0.933 | 0 | 0.000 | 0.333 |
| echo-table-formatting | cli-runner-prompt-input | 0.824 | 1 | 0.031 | 0.000 |
| echo-table-formatting | help-option-groups | 0.990 | 0 | 0.035 | 0.000 |
| echo-table-formatting | argument-nargs-bounds | 0.997 | 0 | 0.010 | 0.000 |
| command-aliases | context-cleanup-callbacks | 0.892 | 0 | 0.025 | 0.500 |
| command-aliases | duration-param-type | 0.826 | 1 | 0.023 | 0.000 |
| command-aliases | cli-runner-prompt-input | 0.988 | 0 | 0.039 | 0.000 |
| command-aliases | help-option-groups | 0.893 | 0 | 0.134 | 0.333 |
| command-aliases | argument-nargs-bounds | 0.733 | 1 | 0.000 | 0.500 |
| context-cleanup-callbacks | duration-param-type | 0.998 | 0 | 0.007 | 0.000 |
| context-cleanup-callbacks | cli-runner-prompt-input | 0.993 | 0 | 0.023 | 0.000 |
| context-cleanup-callbacks | help-option-groups | 0.896 | 0 | 0.013 | 0.500 |
| context-cleanup-callbacks | argument-nargs-bounds | 0.793 | 0 | 0.022 | 1.000 |
| duration-param-type | cli-runner-prompt-input | 0.981 | 0 | 0.064 | 0.000 |
| duration-param-type | help-option-groups | 1.000 | 0 | 0.000 | 0.000 |
| duration-param-type | argument-nargs-bounds | 0.831 | 1 | 0.007 | 0.000 |
| cli-runner-prompt-input | help-option-groups | 1.000 | 0 | 0.000 | 0.000 |
| cli-runner-prompt-input | argument-nargs-bounds | 0.995 | 0 | 0.015 | 0.000 |
| help-option-groups | argument-nargs-bounds | 0.896 | 0 | 0.013 | 0.500 |

## Rejected candidates

| ID | Title | Reason |
|---|---|---|
| argument-show-envvar | Support show_envvar in Argument help formatting | invalid: failed an earlier gate (e.g. G1 novelty) |
| command-fallback-handler | Add fallback_command to Group for handling unknown subcommands | near-duplicate of command-aliases (Support command aliases for subcommands in Group): shares subsystem (commands) and surface (cli_parsing); text cosine 0.526 > 0.5 |
| context-meta-scope | Add Context.scoped_meta context manager for temporary metadata | near-duplicate of echo-table-formatting (Add echo_table utility function for aligned tabular output): shares change_kind (new_api) and surface (python_api) |
| group-sort-commands | Support sort_commands option on Group for command order preservation | near-duplicate of help-option-groups (Support section headings for option groups in help text): shares subsystem (help) and surface (help_text) |
| mutually-exclusive-options | Support mutually exclusive option groups via Option parameter | not needed: the requested 9 tasks were already selected |
| open-file-atomic-backup | Support backup_extension parameter in open_file for atomic writes | not needed: the requested 9 tasks were already selected |
| option-required-if | Add required_if conditional constraint to Option | not needed: the requested 9 tasks were already selected |
| prompt-select-menu | Add prompt_select function for choosing items from a list | near-duplicate of prompt-mask-char (Support hide_input_char in prompt for custom password masking): shares subsystem (termui) and surface (interactive_prompt) |
| regex-param-type | Add Regex parameter type for string pattern validation | near-duplicate of duration-param-type (Add Duration parameter type for parsing time spans into timedelta): shares subsystem (types) and surface (cli_parsing); touched-file Jaccard 1.000 > 0.5 in the same subsystem (types) |

## Rule

Two shipped tasks may share at most one of the three grid axes (subsystem, change kind, surface), must have a bag-of-words text cosine of at most 0.5, and may not touch mostly the same files (Jaccard above 0.5) inside one subsystem; among the candidates that pass, the selector greedily adds the one farthest from everything already chosen, so a re-skinned variant of an idea is rejected instead of being counted as variation.


## Wave 2: candidates kept apart from the tasks that passed earlier

# Variation evidence

Selected 4 of 9 candidates (requested 4). Coverage: 8/10 subsystems, 7/7 change kinds, 5/6 surfaces.

## Selected tasks (variation grid)

| # | Title | Subsystem | Change kind | Surface | Files |
|---|---|---|---|---|---|
| 1 | Add fallback_command to Group for handling unknown subcommands | commands | error_behaviour | cli_parsing | `src/click/core.py` |
| 2 | Add prompt_select function for choosing items from a list | termui | new_api | interactive_prompt | `src/click/termui.py`, `src/click/__init__.py` |
| 3 | Support backup_extension parameter in open_file for atomic writes | utils | new_attribute | environment | `src/click/utils.py` |
| 4 | Support mutually exclusive option groups via Option parameter | options | cross_param_interaction | cli_parsing | `src/click/core.py` |

## Pairwise distance

Min 0.611, mean 0.920 over 36 pairs (distance = 0.5 x axis difference + 0.3 x text difference + 0.2 x file difference; 1.0 = nothing shared).

| A | B | Distance | Shared axes | Text cosine | File Jaccard |
|---|---|---|---|---|---|
| shell-completion-grouping | echo-table-formatting | 0.994 | 0 | 0.020 | 0.000 |
| shell-completion-grouping | context-cleanup-callbacks | 0.998 | 0 | 0.007 | 0.000 |
| shell-completion-grouping | duration-param-type | 0.994 | 0 | 0.021 | 0.000 |
| shell-completion-grouping | help-option-groups | 0.984 | 0 | 0.053 | 0.000 |
| shell-completion-grouping | command-fallback-handler | 0.990 | 0 | 0.033 | 0.000 |
| shell-completion-grouping | prompt-select-menu | 0.997 | 0 | 0.009 | 0.000 |
| shell-completion-grouping | open-file-atomic-backup | 0.828 | 1 | 0.018 | 0.000 |
| shell-completion-grouping | mutually-exclusive-options | 0.998 | 0 | 0.008 | 0.000 |
| echo-table-formatting | context-cleanup-callbacks | 0.833 | 1 | 0.000 | 0.000 |
| echo-table-formatting | duration-param-type | 0.933 | 0 | 0.000 | 0.333 |
| echo-table-formatting | help-option-groups | 0.990 | 0 | 0.035 | 0.000 |
| echo-table-formatting | command-fallback-handler | 0.998 | 0 | 0.009 | 0.000 |
| echo-table-formatting | prompt-select-menu | 0.746 | 1 | 0.070 | 0.333 |
| echo-table-formatting | open-file-atomic-backup | 0.692 | 1 | 0.139 | 0.500 |
| echo-table-formatting | mutually-exclusive-options | 1.000 | 0 | 0.000 | 0.000 |
| context-cleanup-callbacks | duration-param-type | 0.998 | 0 | 0.007 | 0.000 |
| context-cleanup-callbacks | help-option-groups | 0.896 | 0 | 0.013 | 0.500 |
| context-cleanup-callbacks | command-fallback-handler | 0.796 | 0 | 0.013 | 1.000 |
| context-cleanup-callbacks | prompt-select-menu | 0.995 | 0 | 0.018 | 0.000 |
| context-cleanup-callbacks | open-file-atomic-backup | 0.986 | 0 | 0.047 | 0.000 |
| context-cleanup-callbacks | mutually-exclusive-options | 0.624 | 1 | 0.031 | 1.000 |
| duration-param-type | help-option-groups | 1.000 | 0 | 0.000 | 0.000 |
| duration-param-type | command-fallback-handler | 0.821 | 1 | 0.041 | 0.000 |
| duration-param-type | prompt-select-menu | 0.916 | 0 | 0.057 | 0.333 |
| duration-param-type | open-file-atomic-backup | 0.997 | 0 | 0.011 | 0.000 |
| duration-param-type | mutually-exclusive-options | 0.825 | 1 | 0.029 | 0.000 |
| help-option-groups | command-fallback-handler | 0.886 | 0 | 0.045 | 0.500 |
| help-option-groups | prompt-select-menu | 0.976 | 0 | 0.079 | 0.000 |
| help-option-groups | open-file-atomic-backup | 1.000 | 0 | 0.000 | 0.000 |
| help-option-groups | mutually-exclusive-options | 0.849 | 0 | 0.171 | 0.500 |
| command-fallback-handler | prompt-select-menu | 0.995 | 0 | 0.015 | 0.000 |
| command-fallback-handler | open-file-atomic-backup | 1.000 | 0 | 0.000 | 0.000 |
| command-fallback-handler | mutually-exclusive-options | 0.611 | 1 | 0.073 | 1.000 |
| prompt-select-menu | open-file-atomic-backup | 1.000 | 0 | 0.000 | 0.000 |
| prompt-select-menu | mutually-exclusive-options | 0.972 | 0 | 0.092 | 0.000 |
| open-file-atomic-backup | mutually-exclusive-options | 0.996 | 0 | 0.012 | 0.000 |

## Rejected candidates

| ID | Title | Reason |
|---|---|---|
| argument-show-envvar | Support show_envvar in Argument help formatting | invalid: failed an earlier gate (e.g. G1 novelty) |
| context-meta-scope | Add Context.scoped_meta context manager for temporary metadata | near-duplicate of echo-table-formatting (Add echo_table utility function for aligned tabular output): shares change_kind (new_api) and surface (python_api) |
| group-sort-commands | Support sort_commands option on Group for command order preservation | near-duplicate of help-option-groups (Support section headings for option groups in help text): shares subsystem (help) and surface (help_text) |
| option-required-if | Add required_if conditional constraint to Option | near-duplicate of command-fallback-handler (Add fallback_command to Group for handling unknown subcommands): shares change_kind (error_behaviour) and surface (cli_parsing) |
| regex-param-type | Add Regex parameter type for string pattern validation | near-duplicate of duration-param-type (Add Duration parameter type for parsing time spans into timedelta): shares subsystem (types) and surface (cli_parsing); touched-file Jaccard 1.000 > 0.5 in the same subsystem (types) |

## Rule

Two shipped tasks may share at most one of the three grid axes (subsystem, change kind, surface), must have a bag-of-words text cosine of at most 0.5, and may not touch mostly the same files (Jaccard above 0.5) inside one subsystem; among the candidates that pass, the selector greedily adds the one farthest from everything already chosen, so a re-skinned variant of an idea is rejected instead of being counted as variation.

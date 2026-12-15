library(tidyverse)
library(jsonlite)
library(writexl)

files <- c("data/zig.json",
           "data/clojure.json",
           "data/elixir.json",
           "data/ocaml.json")

analysis_cutoff <- as.Date("2026-12-11") # Exclusive UTC cutoff for this report.
pinned_cutoff <- Sys.getenv("VITALITY_SNAPSHOT_CUTOFF", unset = "")
if (nzchar(pinned_cutoff) && pinned_cutoff != format(analysis_cutoff, "%Y-%m-%d")) {
  stop("Pinned snapshot cutoff does not match the manuscript cutoff: ",
       pinned_cutoff, " vs ", analysis_cutoff, call. = FALSE)
}
snapshot_end <- format(analysis_cutoff - days(1), "%Y-%m-%d")
raw <- bind_rows(lapply(files, function(f) {
  if (!file.exists(f)) {
    stop("Missing normalized snapshot: ", f, call. = FALSE)
  }
  rows <- tibble(fromJSON(f, flatten = TRUE)$repos)
  # The offline builder verifies declared coverage. A valid window can have zero rows.
  # Direct renders without a manifest retain the old last-observation safeguard.
  if (!nzchar(pinned_cutoff) && !any(substr(rows$created_at, 1, 10) == snapshot_end, na.rm = TRUE)) {
    stop("Snapshot ", f, " does not reach the report's expected end date (",
         snapshot_end, " UTC). Refusing to label older data as current.", call. = FALSE)
  }
  rows
}))
right_censoring_date <- as.POSIXct(analysis_cutoff, tz = "UTC") - years(1)
last_complete_rate_year <- year(right_censoring_date) - 1L
last_complete_repo_year <- year(analysis_cutoff) - 1L
repos <- raw %>%
  mutate(
    created_at = as.POSIXct(created_at, format = "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
    updated_at = as.POSIXct(updated_at, format = "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
    pushed_at  = as.POSIXct(pushed_at, format = "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
    language   = map_chr(language, 1)
  )

repos <- filter(repos, language %in% c("Clojure", "Elixir", "Zig", "OCaml"))

repos <- filter(repos, owner_type == "User", created_at < as.POSIXct(analysis_cutoff, tz = "UTC"))

if (!"owner_id" %in% names(repos) || !is.numeric(repos$owner_id) ||
    anyNA(repos$owner_id) || any(!is.finite(repos$owner_id) | repos$owner_id <= 0 |
                               repos$owner_id != floor(repos$owner_id))) {
  stop("Every eligible repository must have a valid stable GitHub owner ID.", call. = FALSE)
}

repos <- repos %>%
  arrange(owner_id, created_at, id) %>%
  group_by(owner_id, language) %>%
  mutate(
    owner_repo_sequence = case_when(
      n() == 1                        ~ "Only",
      row_number() == 1               ~ "First",
      row_number() == n() & created_at < right_censoring_date ~ "Last",
      row_number() == n()             ~ "Other",
      TRUE                            ~ "Other"
    )
  ) %>%
  ungroup()

replacement_rate <- repos %>%
  mutate(year = format(created_at, "%Y")) %>%
  group_by(year, language) %>%
  summarise(
    observed_owners = n_distinct(owner_id),
    first_count = sum(owner_repo_sequence == "First") + sum(owner_repo_sequence == "Only"),
    last_count  = sum(owner_repo_sequence == "Last") + sum(owner_repo_sequence == "Only" & created_at < right_censoring_date),
    rate        = first_count / last_count,
    .groups = "drop"
  ) %>%
  filter(as.integer(year) >= 2020, as.integer(year) <= last_complete_rate_year)

replacement_rate_full <- repos %>%
  mutate(year = format(created_at, "%Y")) %>%
  group_by(year, language) %>%
  summarise(
    observed_owners = n_distinct(owner_id),
    first_count = sum(owner_repo_sequence == "First") + sum(owner_repo_sequence == "Only"),
    last_count  = sum(owner_repo_sequence == "Last") + sum(owner_repo_sequence == "Only" & created_at < right_censoring_date),
    rate        = first_count / last_count,
    .groups = "drop"
  ) %>%
  filter(as.integer(year) <= last_complete_rate_year)

n_repos_total    <- nrow(repos)
n_owners_total   <- n_distinct(repos$owner_id)

repo_counts_by_year <- repos %>% count(language, year = year(created_at), name = "repositories")
repos <- filter(repos, created_at >= "2020-01-01")

#lang_colors <- c(
#  "Clojure" = "#1565C0",
#  "Elixir"  = "#E87722",
#  "Zig"    = "#6A1B9A",
#  "Erlang"    = "#000000"
#)

#lang_linetypes <- c(
#  "Clojure" = "solid",
#  "Elixir"  = "dashed",
#  "Zig"    = "solid",
#  "Erlang"    = "solid"
#)
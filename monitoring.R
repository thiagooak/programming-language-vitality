#!/usr/bin/env Rscript

# Weekly monitoring for programming-language community vitality.
#
# This script keeps the paper's operationalization:
#   * GitHub public repositories whose primary language is one of the four
#     study languages;
#   * individual owners only (owner_type == "User");
#   * First/Only repositories as arrivals and Last/Only repositories as
#     departures;
#   * a one-year right-censoring window for departure events.
#
# It adds monitoring-oriented outputs:
#   * weekly repository creation with matched ISO-week year-on-year changes;
#   * rolling 12-week metrics to reduce noise;
#   * annual replacement-rate context;
#   * an action log and exploratory pre/post action effects.
#
# Usage:
#   Rscript monitoring.R
#   Rscript monitoring.R --cutoff-date=2026-05-01 --rolling-weeks=12
#   Rscript monitoring.R --data-dir=data --output-dir=monitoring

suppressPackageStartupMessages({
  library(tidyverse)
  library(lubridate)
  library(jsonlite)
  library(scales)
})

LANGUAGES <- c("Clojure", "Elixir", "OCaml", "Zig")

parse_args <- function(arguments) {
  values <- list(
    data_dir = "data",
    output_dir = "monitoring",
    cutoff_date = "",
    history_years = "5",
    rolling_weeks = "12",
    censor_days = "365"
  )

  i <- 1L
  while (i <= length(arguments)) {
    argument <- arguments[[i]]
    if (!startsWith(argument, "--")) {
      i <- i + 1L
      next
    }

    argument <- sub("^--", "", argument)
    if (grepl("=", argument, fixed = TRUE)) {
      pieces <- strsplit(argument, "=", fixed = TRUE)[[1]]
      key <- pieces[[1]]
      value <- paste(pieces[-1], collapse = "=")
    } else {
      key <- argument
      if (i < length(arguments) && !startsWith(arguments[[i + 1L]], "--")) {
        value <- arguments[[i + 1L]]
        i <- i + 1L
      } else {
        value <- "TRUE"
      }
    }

    key <- gsub("-", "_", key, fixed = TRUE)

    if (!key %in% names(values)) {
      stop("Unknown option: --", key, call. = FALSE)
    }
    values[[key]] <- value
    i <- i + 1L
  }

  values
}

safe_mean <- function(x) {
  if (length(x) == 0L || all(is.na(x))) return(NA_real_)
  mean(x, na.rm = TRUE)
}

safe_median <- function(x) {
  if (length(x) == 0L || all(is.na(x))) return(NA_real_)
  median(x, na.rm = TRUE)
}

percent_change <- function(value, baseline) {
  ifelse(!is.na(baseline) & baseline > 0, value / baseline - 1, NA_real_)
}

rolling_sum <- function(x, window) {
  vapply(seq_along(x), function(i) {
    if (i < window) return(NA_real_)
    sum(x[(i - window + 1L):i], na.rm = TRUE)
  }, numeric(1))
}

load_repositories <- function(data_dir) {
  paths <- file.path(data_dir, paste0(tolower(LANGUAGES), ".json"))
  missing <- paths[!file.exists(paths)]
  if (length(missing) > 0L) {
    stop(
      "Missing merged data file(s): ", paste(missing, collapse = ", "),
      ". Run `node merge-normalize.js` after fetching data.",
      call. = FALSE
    )
  }

  bind_rows(lapply(paths, function(path) {
    payload <- fromJSON(path, flatten = TRUE)
    if (is.null(payload$repos)) stop("No `repos` field found in ", path, call. = FALSE)
    as_tibble(payload$repos)
  })) %>%
    transmute(
      repo_id = as.character(id),
      owner_login = as.character(owner_login),
      owner_type = as.character(owner_type),
      language = as.character(language),
      created_at = ymd_hms(created_at, tz = "UTC", quiet = TRUE),
      created_date = as.Date(created_at)
    )
}

classify_owner_events <- function(repos, cutoff_date, censor_days) {
  right_censoring_date <- cutoff_date - days(censor_days)

  repos %>%
    arrange(owner_login, language, created_at, repo_id) %>%
    group_by(owner_login, language) %>%
    mutate(
      owner_repo_count = n(),
      owner_repo_position = row_number(),
      owner_repo_sequence = case_when(
        owner_repo_count == 1L ~ "Only",
        owner_repo_position == 1L ~ "First",
        owner_repo_position == owner_repo_count & created_date < right_censoring_date ~ "Last",
        TRUE ~ "Other"
      ),
      departure_observed = owner_repo_sequence == "Last" |
        (owner_repo_sequence == "Only" & created_date < right_censoring_date)
    ) %>%
    ungroup()
}

make_weekly_metrics <- function(repos, classified_repos, cutoff_date, rolling_weeks, history_years) {
  last_complete_week <- floor_date(cutoff_date, unit = "week", week_start = 1) - days(7)
  first_week <- floor_date(min(repos$created_date, na.rm = TRUE), unit = "week", week_start = 1)

  if (last_complete_week < first_week) {
    stop("The cutoff date is earlier than the first complete week in the data.", call. = FALSE)
  }

  week_starts <- seq.Date(first_week, last_complete_week, by = "7 days")
  week_grid <- expand_grid(language = LANGUAGES, week_start = week_starts)

  creation_counts <- repos %>%
    mutate(week_start = floor_date(created_date, unit = "week", week_start = 1)) %>%
    count(language, week_start, name = "repos_created")

  creator_counts <- repos %>%
    mutate(week_start = floor_date(created_date, unit = "week", week_start = 1)) %>%
    group_by(language, week_start) %>%
    summarise(unique_creators = n_distinct(owner_login), .groups = "drop")

  event_counts <- classified_repos %>%
    mutate(week_start = floor_date(created_date, unit = "week", week_start = 1)) %>%
    group_by(language, week_start) %>%
    summarise(
      first_repos = sum(owner_repo_sequence %in% c("First", "Only")),
      last_repos = sum(departure_observed),
      .groups = "drop"
    )

  weekly <- week_grid %>%
    left_join(creation_counts, by = c("language", "week_start")) %>%
    left_join(creator_counts, by = c("language", "week_start")) %>%
    left_join(event_counts, by = c("language", "week_start")) %>%
    mutate(
      repos_created = replace_na(repos_created, 0L),
      unique_creators = replace_na(unique_creators, 0L),
      first_repos = replace_na(first_repos, 0L),
      last_repos = replace_na(last_repos, 0L),
      week_year = isoyear(week_start),
      week_number = isoweek(week_start)
    ) %>%
    group_by(language) %>%
    arrange(week_start, .by_group = TRUE) %>%
    mutate(
      rolling_repos = rolling_sum(repos_created, rolling_weeks),
      rolling_first_repos = rolling_sum(first_repos, rolling_weeks),
      rolling_last_repos = rolling_sum(last_repos, rolling_weeks),
      rolling_replacement_rate = ifelse(
        rolling_last_repos > 0,
        rolling_first_repos / rolling_last_repos,
        NA_real_
      )
    ) %>%
    ungroup()

  prior_year <- weekly %>%
    transmute(
      language,
      week_year = week_year + 1L,
      week_number,
      prior_year_repos = repos_created,
      prior_year_rolling_repos = rolling_repos
    )

  current_year <- max(weekly$week_year, na.rm = TRUE)
  historical_baseline <- weekly %>%
    filter(
      week_year < current_year,
      week_year >= current_year - history_years
    ) %>%
    group_by(language, week_number) %>%
    summarise(
      historical_years = n_distinct(week_year),
      historical_median_repos = safe_median(repos_created),
      historical_median_rolling_repos = safe_median(rolling_repos),
      .groups = "drop"
    )

  weekly %>%
    left_join(prior_year, by = c("language", "week_year", "week_number")) %>%
    left_join(historical_baseline, by = c("language", "week_number")) %>%
    mutate(
      yoy_repos_pct = percent_change(repos_created, prior_year_repos),
      vs_historical_median_pct = percent_change(repos_created, historical_median_repos),
      rolling_yoy_pct = percent_change(rolling_repos, prior_year_rolling_repos),
      rolling_vs_historical_median_pct = percent_change(
        rolling_repos,
        historical_median_rolling_repos
      )
    ) %>%
    arrange(language, week_start)
}

make_annual_metrics <- function(repos, classified_repos, cutoff_date, censor_days) {
  # Do not report a partial calendar year as if it were a complete year.
  last_complete_year <- year(cutoff_date) - 1L
  last_reliable_departure_year <- year(cutoff_date - censor_days) - 1L

  annual_repos <- repos %>%
    mutate(year = year(created_date)) %>%
    filter(year <= last_complete_year) %>%
    count(language, year, name = "repos_created")

  annual_events <- classified_repos %>%
    mutate(year = year(created_date)) %>%
    filter(year <= last_complete_year) %>%
    group_by(language, year) %>%
    summarise(
      first_repos = sum(owner_repo_sequence %in% c("First", "Only")),
      last_repos = sum(departure_observed),
      .groups = "drop"
    )

  annual_repos %>%
    full_join(annual_events, by = c("language", "year")) %>%
    mutate(
      repos_created = replace_na(repos_created, 0L),
      first_repos = replace_na(first_repos, 0L),
      # The year containing the censoring date has incomplete departure data.
      departure_data_complete = year <= last_reliable_departure_year,
      last_repos = ifelse(
        departure_data_complete,
        replace_na(last_repos, 0L),
        NA_real_
      ),
      replacement_rate = ifelse(
        departure_data_complete & last_repos > 0,
        first_repos / last_repos,
        NA_real_
      )
    ) %>%
    group_by(language) %>%
    arrange(year, .by_group = TRUE) %>%
    mutate(
      repos_created_yoy_pct = percent_change(repos_created, lag(repos_created)),
      replacement_rate_yoy_pct = percent_change(replacement_rate, lag(replacement_rate))
    ) %>%
    ungroup() %>%
    arrange(language, year)
}

read_actions <- function(output_dir) {
  action_path <- file.path(output_dir, "actions.csv")
  if (!file.exists(action_path)) {
    write_csv(
      tibble(
        action_date = as.Date(character()),
        language = character(),
        action = character(),
        channel = character(),
        notes = character()
      ),
      action_path
    )
    message("Created action log template: ", action_path)
  }

  actions <- read_csv(
    action_path,
    col_types = cols(
      action_date = col_date(),
      language = col_character(),
      action = col_character(),
      channel = col_character(),
      notes = col_character(),
      .default = col_guess()
    ),
    show_col_types = FALSE
  )

  required <- c("action_date", "language", "action", "channel", "notes")
  missing <- setdiff(required, names(actions))
  if (length(missing) > 0L) {
    stop(
      "actions.csv is missing column(s): ", paste(missing, collapse = ", "),
      call. = FALSE
    )
  }

  actions %>%
    select(all_of(required)) %>%
    filter(
      !is.na(action_date),
      !is.na(language),
      str_squish(language) != "",
      !is.na(action),
      str_squish(action) != ""
    ) %>%
    mutate(action_id = row_number()) %>%
    select(action_id, everything())
}

make_action_effects <- function(actions, weekly, languages, rolling_weeks, last_complete_week) {
  if (nrow(actions) == 0L) {
    return(tibble(
      action_id = integer(), action_date = as.Date(character()),
      language = character(), action = character(), channel = character(), notes = character(),
      pre_weeks = integer(), post_weeks_available = integer(), post_window_complete = logical(),
      pre_raw_mean = numeric(), post_raw_mean = numeric(), raw_change_pct = numeric(),
      pre_seasonal_index = numeric(), post_seasonal_index = numeric(),
      seasonally_adjusted_change_pct = numeric(), signal = character()
    ))
  }

  effects <- pmap_dfr(actions, function(action_id, action_date, language, action, channel, notes) {
    targets <- if (str_to_lower(str_squish(language)) %in% c("all", "all languages")) {
      languages
    } else {
      language
    }

    map_dfr(targets, function(target_language) {
      action_week <- floor_date(action_date, unit = "week", week_start = 1)
      target_weeks <- weekly %>%
        filter(
          language == target_language,
          week_start >= action_week - days(7 * rolling_weeks),
          week_start < action_week + days(7 * rolling_weeks)
        )

      pre <- target_weeks %>% filter(week_start < action_week)
      post <- target_weeks %>% filter(week_start >= action_week)
      seasonal_index <- function(data) {
        # A matched prior-year week is preferred; the historical seasonal
        # median fills gaps where the prior year has zero/no observations.
        index <- ifelse(
          !is.na(data$prior_year_repos) & data$prior_year_repos > 0,
          data$repos_created / data$prior_year_repos,
          ifelse(
            !is.na(data$historical_median_repos) & data$historical_median_repos > 0,
            data$repos_created / data$historical_median_repos,
            NA_real_
          )
        )
        safe_mean(index)
      }

      pre_raw <- safe_mean(pre$repos_created)
      post_raw <- safe_mean(post$repos_created)
      pre_index <- seasonal_index(pre)
      post_index <- seasonal_index(post)
      adjusted_change <- percent_change(post_index, pre_index)
      post_complete <- action_week + days(7 * (rolling_weeks - 1L)) <= last_complete_week

      signal <- case_when(
        is.na(adjusted_change) ~ "insufficient comparable data",
        !post_complete ~ "partial post-period; continue tracking",
        adjusted_change >= 0.15 ~ "promising signal; consider repeating",
        adjusted_change <= -0.15 ~ "negative signal; investigate before repeating",
        TRUE ~ "no clear signal"
      )

      tibble(
        action_id = action_id,
        action_date = action_date,
        language = target_language,
        action = action,
        channel = channel,
        notes = notes,
        pre_weeks = nrow(pre),
        post_weeks_available = nrow(post),
        post_window_complete = post_complete,
        pre_raw_mean = pre_raw,
        post_raw_mean = post_raw,
        raw_change_pct = percent_change(post_raw, pre_raw),
        pre_seasonal_index = pre_index,
        post_seasonal_index = post_index,
        seasonally_adjusted_change_pct = adjusted_change,
        signal = signal
      )
    })
  })

  effects %>% arrange(action_date, action_id, language)
}

write_plot <- function(plot, path, width = 10, height = 6) {
  ggsave(path, plot, width = width, height = height, dpi = 160, bg = "white")
}

make_plots <- function(weekly, annual, output_dir, rolling_weeks, history_years,
                       departure_last_complete_week) {
  latest_year <- max(weekly$week_year, na.rm = TRUE)
  first_plot_year <- max(min(weekly$week_year), latest_year - history_years)
  recent <- weekly %>% filter(week_year >= first_plot_year)

  earlier <- recent %>% filter(week_year < latest_year)
  latest <- recent %>% filter(week_year == latest_year)

  p_creation <- ggplot() +
    geom_line(
      data = earlier,
      aes(week_number, repos_created, group = week_year),
      color = "grey75", linewidth = 0.45, alpha = 0.8
    ) +
    geom_line(
      data = latest,
      aes(week_number, repos_created),
      color = "#1565C0", linewidth = 0.9
    ) +
    facet_wrap(~language, scales = "free_y") +
    scale_x_continuous(breaks = pretty_breaks(8)) +
    labs(
      x = "ISO week",
      y = "Repositories created",
      title = "Weekly repository creation",
      subtitle = paste0("Blue = latest year (", latest_year, "); grey = prior ", history_years, " years")
    ) +
    theme_minimal(base_size = 12) +
    theme(panel.grid.minor = element_blank())
  write_plot(p_creation, file.path(output_dir, "weekly_repository_creation.png"))

  p_yoy <- latest %>%
    filter(!is.na(rolling_yoy_pct)) %>%
    ggplot(aes(week_start, rolling_yoy_pct, fill = rolling_yoy_pct >= 0)) +
    geom_col(show.legend = FALSE) +
    geom_hline(yintercept = 0, color = "grey45", linewidth = 0.4) +
    facet_wrap(~language, ncol = 2) +
    scale_y_continuous(labels = label_percent(accuracy = 1)) +
    scale_fill_manual(values = c("TRUE" = "#2E7D32", "FALSE" = "#C62828")) +
    labs(
      x = NULL,
      y = paste0(rolling_weeks, "-week YoY change"),
      title = "Weekly repository creation: year-on-year signal",
      subtitle = "Each bar compares the same ISO weeks one year apart; positive values indicate improvement."
    ) +
    theme_minimal(base_size = 12) +
    theme(panel.grid.minor = element_blank())
  write_plot(p_yoy, file.path(output_dir, "weekly_repository_yoy.png"))

  p_replacement <- weekly %>%
    filter(
      week_start <= departure_last_complete_week,
      !is.na(rolling_replacement_rate)
    ) %>%
    ggplot(aes(week_start, rolling_replacement_rate, color = language)) +
    geom_line(linewidth = 0.8) +
    geom_hline(yintercept = 1, linetype = "dashed", color = "grey45", linewidth = 0.4) +
    facet_wrap(~language, scales = "free_y") +
    labs(
      x = NULL,
      y = paste0(rolling_weeks, "-week replacement rate"),
      title = "Rolling replacement rate",
      subtitle = paste0(
        "First/Only repositories divided by Last/Only repositories; reliable through ",
        departure_last_complete_week, "."
      )
    ) +
    theme_minimal(base_size = 12) +
    theme(legend.position = "none", panel.grid.minor = element_blank())
  write_plot(p_replacement, file.path(output_dir, "rolling_replacement_rate.png"))

  p_annual <- annual %>%
    filter(!is.na(replacement_rate)) %>%
    ggplot(aes(year, replacement_rate, color = language)) +
    geom_line(linewidth = 0.8) +
    geom_point(size = 1.5) +
    geom_hline(yintercept = 1, linetype = "dashed", color = "grey45", linewidth = 0.4) +
    facet_wrap(~language, scales = "free_y") +
    labs(
      x = "Year",
      y = "Replacement rate",
      title = "Annual replacement-rate context",
      subtitle = "The weekly view should be interpreted alongside this longer-term baseline."
    ) +
    theme_minimal(base_size = 12) +
    theme(legend.position = "none", panel.grid.minor = element_blank())
  write_plot(p_annual, file.path(output_dir, "annual_replacement_rate.png"))
}

write_monitoring_readme <- function(output_dir, cutoff_date, last_complete_week, rolling_weeks) {
  path <- file.path(output_dir, "README.md")
  if (file.exists(path)) return(invisible(NULL))

  writeLines(c(
    "# Vitality monitoring outputs",
    "",
    paste0("Generated through the week starting **", last_complete_week, "**."),
    paste0("Repository data cutoff: **", cutoff_date, "** (exclusive)."),
    "",
    "- `latest_summary.csv`: latest weekly scorecard by language.",
    "- `weekly_metrics.csv`: weekly repository creation, matched prior-year weeks, rolling metrics, and event counts.",
    "- `annual_metrics.csv`: annual repository totals and replacement-rate context.",
    "- `actions.csv`: editable action log. Add one action per row; use `All` in `language` for a cross-language action.",
    "- `action_effects.csv`: exploratory pre/post action comparisons, seasonally adjusted where possible.",
    "- `weekly_repository_creation.png`: weekly seasonality view.",
    "- `weekly_repository_yoy.png`: rolling year-on-year signal.",
    "- `rolling_replacement_rate.png`: paper metric at a weekly cadence.",
    "- `annual_replacement_rate.png`: longer-term context.",
    "",
    paste0("Action effects use a ", rolling_weeks, "-week pre-period and post-period. They are descriptive, not causal: record major confounders in `notes`.")
  ), path)
}

main <- function() {
  options(dplyr.summarise.inform = FALSE)
  arguments <- parse_args(commandArgs(trailingOnly = TRUE))
  data_dir <- arguments$data_dir
  output_dir <- arguments$output_dir
  dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)

  rolling_weeks <- as.integer(arguments$rolling_weeks)
  history_years <- as.integer(arguments$history_years)
  censor_days <- as.integer(arguments$censor_days)
  if (is.na(rolling_weeks) || rolling_weeks < 1L) stop("rolling-weeks must be a positive integer.", call. = FALSE)
  if (is.na(history_years) || history_years < 1L) stop("history-years must be a positive integer.", call. = FALSE)
  if (is.na(censor_days) || censor_days < 1L) stop("censor-days must be a positive integer.", call. = FALSE)

  raw_repos <- load_repositories(data_dir)
  data_latest_date <- max(raw_repos$created_date, na.rm = TRUE)
  cutoff_date <- if (identical(arguments$cutoff_date, "")) {
    data_latest_date + days(1)
  } else {
    as.Date(arguments$cutoff_date)
  }
  if (is.na(cutoff_date)) stop("cutoff-date must be an ISO date such as 2026-05-01.", call. = FALSE)

  repos <- raw_repos %>%
    filter(
      owner_type == "User",
      language %in% LANGUAGES,
      !is.na(created_date),
      created_date < cutoff_date
    )
  if (nrow(repos) == 0L) stop("No repositories remain after filtering.", call. = FALSE)

  classified_repos <- classify_owner_events(repos, cutoff_date, censor_days)
  weekly <- make_weekly_metrics(repos, classified_repos, cutoff_date, rolling_weeks, history_years)
  annual <- make_annual_metrics(repos, classified_repos, cutoff_date, censor_days)
  last_complete_week <- max(weekly$week_start)
  departure_data_through <- cutoff_date - censor_days - 1
  departure_last_complete_week <- floor_date(
    cutoff_date - censor_days, unit = "week", week_start = 1
  ) - days(7)

  latest_reliable_replacement <- weekly %>%
    filter(
      week_start <= departure_last_complete_week,
      !is.na(rolling_replacement_rate)
    ) %>%
    group_by(language) %>%
    slice_max(week_start, n = 1, with_ties = FALSE) %>%
    ungroup() %>%
    transmute(
      language,
      replacement_rate_latest_reliable_week = week_start,
      latest_reliable_rolling_replacement_rate = rolling_replacement_rate
    )

  latest_summary <- weekly %>%
    filter(week_start == last_complete_week) %>%
    transmute(
      language,
      latest_week = week_start,
      repos_created,
      unique_creators,
      prior_year_repos,
      yoy_repos_pct,
      historical_median_repos,
      vs_historical_median_pct,
      rolling_repos,
      prior_year_rolling_repos,
      rolling_yoy_pct,
      rolling_replacement_rate,
      departure_data_through,
      historical_years,
      volume_flag = ifelse(rolling_repos < 10, "low volume", "ok"),
      renewal_flag = case_when(
        is.na(rolling_replacement_rate) ~ "insufficient departure data",
        rolling_replacement_rate >= 1 ~ "net renewal",
        TRUE ~ "net contraction"
      ),
      trend_flag = case_when(
        is.na(rolling_yoy_pct) ~ "insufficient YoY data",
        rolling_yoy_pct >= 0.15 ~ "improving",
        rolling_yoy_pct <= -0.15 ~ "weakening",
        TRUE ~ "stable"
      )
    ) %>%
    left_join(latest_reliable_replacement, by = "language") %>%
    arrange(language)

  actions <- read_actions(output_dir)
  action_effects <- make_action_effects(
    actions, weekly, LANGUAGES, rolling_weeks, last_complete_week
  )

  write_csv(weekly, file.path(output_dir, "weekly_metrics.csv"))
  write_csv(annual, file.path(output_dir, "annual_metrics.csv"))
  write_csv(latest_summary, file.path(output_dir, "latest_summary.csv"))
  write_csv(action_effects, file.path(output_dir, "action_effects.csv"))
  make_plots(
    weekly, annual, output_dir, rolling_weeks, history_years,
    departure_last_complete_week
  )
  write_monitoring_readme(output_dir, cutoff_date, last_complete_week, rolling_weeks)

  message("Monitoring complete.")
  message("  Data cutoff: ", cutoff_date)
  message("  Latest complete week: ", last_complete_week)
  message("  Output directory: ", normalizePath(output_dir))
  message("  Actions logged: ", nrow(actions))
}

main()

# Zippto Night Owl — Remaining SQL Outputs (M1, M2, M4, Bonus 7A)

# 01_clean.sql

## cleaning_waterfall

```
 step_num                               step_name  rows_before  rows_after  rows_removed                                                                      fix_applied
        1                         Raw rows loaded       340249      340249             0              Load orders.csv with all_varchar=true to keep raw timestamps intact
        2         Time zone UTC -> IST (in-place)       340249      340249             0                     Add 5h30m to legacy_pos timestamps ending in Z (102224 rows)
        3        City spellings mapped (in-place)       340249      340249             0                                Trim, lowercase, map 13 raw spellings to 4 cities
        4       Deduplicate on (order_id, status)       340249      336547          3702    Keep 1 row per (order_id, status); catches cross-system app/legacy_pos copies
        5    Drop QA test orders (is_test = true)       336547      335647           900                          Filter out is_test = true (all customer_id = C_TEST_QA)
        6 Join refunds to parent & keep DELIVERED       335647      316981         18666 Roll up -R refund rows onto parent order_id; exclude CANCELLED and REFUNDED rows
```

## cleaning_order_check

```
 raw_rows  test_removed_first  after_test_first  dupes_removed_second  final_all_statuses  final_delivered
   340249                 917            339332                  3685              335647           316981
```

# 02_margin.sql

## cost_params

```
 gross_margin_rate  packaging_cost  night_store_cost
              0.22             7.0            2300.0
```

## store_cost_audit

```
 store_nights  empty_store_nights  total_night_orders_on_calendar  allocated_store_cost  unallocated_store_cost  total_store_cost
          896                   0                         29343.0             2060800.0                     0.0         2060800.0
```

## margin_by_hour_band

```
 hour_band_order     hour_band  orders  avg_gmv  avg_discount  avg_delivery_fee  avg_net_revenue  avg_rider_cost  avg_packaging  cm_before_store_per_order  allocated_store_cost  unallocated_store_cost  cm_after_store_per_order  total_cm_before_store  total_cm_after_store
               1   Night 00-04   29343   475.08         10.84             11.58           113.71            58.0            7.0                      48.71             2060800.0                     0.0                    -21.52             1429286.57            -631513.43
               2   Early 04-10   14529   573.72         11.67             15.00           138.65            34.0            7.0                      97.65                   0.0                     0.0                     97.65             1418762.30            1418762.30
               3     Day 10-17   55451   577.63         11.69             15.00           139.51            34.0            7.0                      98.51                   0.0                     0.0                     98.51             5462235.59            5462235.59
               4 Evening 17-22   59747   573.48         11.77             15.00           138.58            34.0            7.0                      97.58                   0.0                     0.0                     97.58             5829943.37            5829943.37
               5    Late 22-24   14656   575.48         11.74             15.00           139.02            42.0            7.0                      90.02                   0.0                     0.0                     90.02             1319372.51            1319372.51
```

## margin_by_city_period

```
     city period  orders  avg_gmv  avg_net_revenue  avg_rider_cost  cm_before_store_per_order  total_store_cost  empty_store_nights  cm_after_store_per_order  total_cm_after_store  actual_orders_per_store_night  breakeven_orders_per_store_night
Bengaluru    day   48679   574.42           138.80           34.81                      96.98               0.0                   0                     96.98            4721095.36                            NaN                               NaN
Bengaluru  night   10070   477.32           114.39           58.00                      49.39          515200.0                   0                     -1.77             -17815.72                          44.96                             46.57
 Gurugram    day   25770   577.50           139.44           34.81                      97.63               0.0                   0                     97.63            2515802.12                            NaN                               NaN
 Gurugram  night    5239   471.39           112.68           58.00                      47.68          515200.0                   0                    -50.65            -265379.95                          23.39                             48.23
Hyderabad    day   25581   575.15           138.94           34.80                      97.14               0.0                   0                     97.14            2484849.01                            NaN                               NaN
Hyderabad  night    5061   478.21           114.65           58.00                      49.65          515200.0                   0                    -52.14            -263896.17                          22.59                             46.32
   Mumbai    day   44353   575.08           138.96           34.82                      97.14               0.0                   0                     97.14            4308567.26                            NaN                               NaN
   Mumbai  night    8973   472.94           113.01           58.00                      48.01          515200.0                   0                     -9.41             -84421.58                          40.06                             47.91
```

## gmv_waterfall_night_vs_day

```
period  orders  gmv_per_order  discount_per_order  net_gmv_after_disc_per_order  cogs_per_order  delivery_fee_per_order  net_revenue_per_order  rider_cost_per_order  packaging_per_order  cm_before_store_per_order  store_cost_per_order  contribution_per_order
 night   29343         475.08              -10.84                        464.24         -362.10                   11.58                 113.71                -58.00                 -7.0                      48.71                -70.23                  -21.52
   day  144383         575.30              -11.73                        563.57         -439.59                   15.00                 138.99                -34.81                 -7.0                      97.17                 -0.00                   97.17
```

## margin_refund_sensitivity

```
 scenario_order                                         scenario period  orders  refund_impact_per_order  cm_before_store_per_order  cm_after_store_per_order  total_cm_after_store  actual_orders_per_store_night  breakeven_orders_per_store_night
              1        Primary (cost sheet: no refund deduction)  night   29343                     0.00                      48.71                    -21.52            -631513.43                          32.75                             47.22
              2 Sensitivity (a): lose 22% margin on refunded GMV  night   29343                    -2.84                      45.87                    -24.36            -714893.05                          32.75                             50.14
              3       Sensitivity (b): lose 100% of refunded GMV  night   29343                   -12.92                      35.79                    -34.44           -1010511.71                          32.75                             64.26
              1        Primary (cost sheet: no refund deduction)    day  144383                     0.00                      97.17                     97.17           14030313.76                            NaN                               NaN
              2 Sensitivity (a): lose 22% margin on refunded GMV    day  144383                    -2.29                      94.88                     94.88           13699481.55                            NaN                               NaN
              3       Sensitivity (b): lose 100% of refunded GMV    day  144383                   -10.42                      86.76                     86.76           12526531.01                            NaN                               NaN
```

## breakeven_summary

```
      city  store_nights  night_orders  actual_orders_per_store_night  cm_before_store_per_order  breakeven_orders_per_store_night  gap_orders_per_store_night
ALL CITIES           896       29343.0                          32.75                      48.71                             47.22                      -14.47
 Bengaluru           224       10070.0                          44.96                      49.39                             46.57                       -1.61
    Mumbai           224        8973.0                          40.06                      48.01                             47.91                       -7.85
 Hyderabad           224        5061.0                          22.59                      49.65                             46.32                      -23.73
  Gurugram           224        5239.0                          23.39                      47.68                             48.23                      -24.84
```

# 04_experiment.sql

## exp_city_balance

```
     city  free_delivery  control  total  free_share_pct
Bengaluru           7255     7119  14374           50.47
 Gurugram           3729     3798   7527           49.54
Hyderabad           3727     3731   7458           49.97
   Mumbai           6387     6254  12641           50.53
```

## exp_delivery_fee_check

```
experiment_group  delivery_fee  night_orders
         control          25.0         13589
   free_delivery           0.0         15754
```

## exp_night_economics_by_group

```
experiment_group  night_orders  avg_gmv  avg_discount  avg_delivery_fee  cm_before_store_per_order  implied_breakeven_orders_per_store_night  night15_order_share_pct  save15_order_share_pct
   free_delivery         15754   475.54         10.73               0.0                      37.26                                     61.73                    18.01                     0.0
         control         13589   474.54         10.97              25.0                      61.99                                     37.11                    18.25                     0.0
```

# 05_day_behaviour.sql

## day_behaviour_weekly

```
 week_num  is_night_user  users  day_orders  day_orders_per_user
        1              1   8968        3896             0.434434
        1              0  33032       14035             0.424891
        2              1   8968        3894             0.434211
        2              0  33032       13947             0.422227
        3              1   8968        3852             0.429527
        3              0  33032       14037             0.424952
        4              1   8968        3830             0.427074
        4              0  33032       14163             0.428766
        5              1   8968        3839             0.428078
        5              0  33032       14119             0.427434
        6              1   8968        3853             0.429639
        6              0  33032       13960             0.422620
        7              1   8968        3858             0.430196
        7              0  33032       13840             0.418988
        8              1   8968        3953             0.440789
        8              0  33032       14179             0.429250
        9              1   8968        3836             0.427743
        9              0  33032       14172             0.429039
       10              1   8968        3854             0.429750
       10              0  33032       14289             0.432581
       11              1   8968        3843             0.428524
       11              0  33032       14334             0.433943
       12              1   8968        3862             0.430642
       12              0  33032       14235             0.430946
       13              1   8968        3805             0.424286
       13              0  33032       14079             0.426223
       14              1   8968        3925             0.437667
       14              0  33032       14232             0.430855
       15              1   8968        3899             0.434768
       15              0  33032       14082             0.426314
       16              1   8968        3818             0.425736
       16              0  33032       14118             0.427404
```

# 05_day_behaviour.sql (summary)
## day_behaviour_customer_summary

```
 is_night_user  users  avg_pre_day_orders  avg_post_day_orders  avg_delta_day_orders
             1   8968               3.454                3.439                -0.015
             0  33032               3.399                3.437                 0.038
```
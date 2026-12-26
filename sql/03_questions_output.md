# Zippto Night Owl — SQL Query Outputs (Q1–Q12)

## q01_delivered_orders

```
 delivered_orders
           316981
```


## q02_net_gmv_by_city

```
 city_rank      city     net_gmv
         1 Bengaluru 32123771.74
         2    Mumbai 29164027.49
         3  Gurugram 17017372.66
         4 Hyderabad 16815852.52
```


## q03_night_order_share

```
 night_share_pct  night_orders  total_orders
           16.89         29343        173726
```


## q04_aov_night_vs_day

```
period  avg_gmv
 night   475.08
   day   575.30
```


## q05_ontime_pct

```
period  on_time_pct
 night        80.31
   day        66.58
```


## q06_cm_per_order

```
period  cm_per_order
 night        -21.52
   day         97.17
```


## q07_worst_city_night_cm

```
     city  night_cm_per_order
Hyderabad              -52.14
 Gurugram              -50.65
   Mumbai               -9.41
Bengaluru               -1.77
```


## q08_night_repeat_rate

```
 repeat_customers  total_night_customers  repeat_rate_pct
             7687                   8968            85.72
```


## q09_refund_rate

```
period  refund_rate_pct  refund_gmv   gross_gmv
 night             2.72   378998.28 13940154.26
   day             1.81  1503782.75 83063651.18
```


## q10_duplicates_removed

```
 duplicates_removed
               3702
```


## q11_raw_utc_rows

```
 raw_utc_rows
       102224
```


## q12_experiment_lift

```
 free_delivery_rate  control_rate  lift_pct  free_delivery_users  control_users  free_delivery_orders  control_orders
           0.746706      0.650129 14.854998                21098          20902               15754.0         13589.0
```

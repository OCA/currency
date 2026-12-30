Use the module as any other provider of *Currency Rate Update*: the scheduled
action updates the rates, and the *Update Rates Now* button on a provider (or
*Update Currency Rates* in the *Actions* menu of the provider list) fetches a
date range once.

Each scheduled run asks again for the last 7 days, in the same request. The
source can have a value for only some of the currencies on the newest day, and
the rate of the current day can still be revised, so the next run completes
and corrects them. Rates of those days that were edited by hand are
overwritten.

A range of up to 366 days and 10 currencies is one request; longer ranges and
more currencies use more (the whole history of 10 currencies is 47). If a long
range stops half way, for instance because the daily quota of the plan is
used up, nothing of it is stored: run it again for the days that are missing.

If an update fails (a key that is not accepted, a plan that has used up its
quota), the reason is posted in the chatter of the provider.

Many businesses do not take the published exchange rate as it is: they use the
rate their bank gives them, or their own. This module lets them decide the
exchange rate of each day, while keeping the published one next to it.

- Before posting a customer invoice, credit note or payment in a foreign
  currency from the screen, a window asks for the exchange rate of the day if
  it is still to decide. It suggests the rate a provider of *Currency Rate
  Update* published, and lets the user accept it or set their own. Cancelling
  leaves the document in draft.
- The decided rate is written in the rates of Odoo for that day, so every
  document of the day uses it. Drafts still at the previous rate take it; a
  rate typed by hand on a document stays.
- Each day keeps the published rate, the rate used, the difference, who decided
  it, when and from where.
- When a provider publishes the rate of a day, the users who can set it get an
  activity to decide it. A company can turn this off.
- A provider never replaces the rate of a day that is already decided.
- Documents posted by code (imports, scheduled actions, a point of sale) do not
  ask: they take the rate Odoo has, and the day is recorded as decided that way.

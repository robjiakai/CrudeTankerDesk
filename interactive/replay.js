// Runs every time the day, the strategy or a switch changes. build_dashboard.py passes in
// the names used here (ships, trades, day, strategy, ...). Nothing is calculated that is
// not already in the page's tables: this only picks which rows to show.

const chosen = strategies[strategy.active]
const last_day = day.end

// ---- Play and pause: move the day slider, which runs this file again ----
if (cb_obj === play) {
  clearInterval(window.replay_timer)
  if (play.active) {
    if (day.value >= last_day) day.value = 0
    window.replay_timer = setInterval(() => {
      if (day.value >= last_day) play.active = false
      else day.value += 1
    }, play_ms)
  }
  play.label = play.active ? "Pause" : "Play"
}
const today = day.value
const date = profit.data.date[today]

// ---- Rows to show: the ships today, and the trades so far ----
function rows_where(source, keep) {
  const rows = []
  for (let i = 0; i < source.data.strategy.length; i++) if (keep(source.data, i)) rows.push(i)
  return rows
}
ship_filter.indices = rows_where(ships, (d, i) => d.strategy[i] === chosen && d.day[i] === today)
const hidden = ports.filter((port, i) => !price_lines[i].visible)
trade_filter.indices = rows_where(trades, (d, i) =>
  d.strategy[i] === chosen && d.day[i] <= today && !hidden.includes(d.port[i]))
ships.change.emit()
trades.change.emit()

// ---- Charts: today's line, the faded future, and which column is drawn ----
for (const box of futures_boxes) box.left = date
for (const line of today_lines) line.location = date

const score_name = scores[score.active]
strategies.forEach((name, i) => {
  profit_lines[i].glyph.y = {field: `${name}_${score_name}`}
  profit_lines[i].glyph.line_width = name === chosen ? 3.5 : 1.5
  profit_lines[i].visible = name !== "hindsight" || show_hindsight.active || name === chosen
})
profit_hover.tooltips = [profit_hover.tooltips[0], ...strategies.map((name, i) =>
  [profit_hover.tooltips[i + 1][0], `@${name}_${score_name}{$0.0}M`])]   // the first line is the date

const view_name = view.active === 0 ? "price" : "gap"
ports.forEach((port, i) => { price_lines[i].glyph.y = {field: `${port}_${view_name}`} })
trade_marks.glyph.y = {field: view_name}

// ---- Words and numbers around the charts ----
const write = (id, text) => { document.getElementById(id).textContent = text }
const money = (millions) => (millions < 0 ? "-$" : "$") + Math.abs(millions).toFixed(1) + "M"

write("date", new Date(date).toLocaleDateString("en-US",
  {month: "long", day: "numeric", year: "numeric", timeZone: "UTC"}))
for (const name of strategies) {
  for (const s of scores) write(`${name}-${s}`, money(profit.data[`${name}_${s}`][today]))
  write(`${name}-sold`, profit.data[`${name}_sold`][today])
  document.getElementById(`${name}-row`).classList.toggle("chosen", name === chosen)
}
for (const i of ship_filter.indices) write(ships.data.ship[i], ships.data.words[i])

package app.tradecortex.ui.overview

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.background
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.tradecortex.R
import app.tradecortex.data.HistoryPoint
import app.tradecortex.ui.common.Format
import app.tradecortex.ui.theme.Gold

/** Portfolio value against "buy and hold BTC" with the same starting money (SPEC §13). */
@Composable
fun EquityChart(points: List<HistoryPoint>, startingCapital: Double, quote: String, modifier: Modifier = Modifier) {
    val equityColor = MaterialTheme.colorScheme.primary
    val gridColor = MaterialTheme.colorScheme.outlineVariant
    if (points.size < 2) {
        Text(
            stringResource(R.string.chart_empty),
            modifier.fillMaxWidth(),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        return
    }
    val values = points.flatMap { listOfNotNull(it.equity, it.benchmark) } + startingCapital
    val min = values.min()
    val max = values.max().let { if (it - min < 1e-9) min + 1 else it }
    val last = points.last()
    val description = stringResource(
        R.string.chart_description,
        Format.money(last.equity, quote),
        last.benchmark?.let { Format.money(it, quote) } ?: "—",
    )
    Column(modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(Format.money(max, quote), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Canvas(Modifier.fillMaxWidth().height(160.dp).semantics { contentDescription = description }) {
            val t0 = points.first().ts
            val span = (points.last().ts - t0).coerceAtLeast(1).toFloat()
            fun x(ts: Long) = (ts - t0) / span * size.width
            fun y(v: Double) = (size.height - ((v - min) / (max - min)) * size.height).toFloat()
            // starting capital line
            val baseY = y(startingCapital)
            drawLine(gridColor, androidx.compose.ui.geometry.Offset(0f, baseY), androidx.compose.ui.geometry.Offset(size.width, baseY), strokeWidth = 1.dp.toPx(),
                pathEffect = PathEffect.dashPathEffect(floatArrayOf(6f, 6f)))
            val bench = points.filter { it.benchmark != null }
            if (bench.size >= 2) {
                val path = Path()
                bench.forEachIndexed { i, p -> if (i == 0) path.moveTo(x(p.ts), y(p.benchmark!!)) else path.lineTo(x(p.ts), y(p.benchmark!!)) }
                drawPath(path, Gold, style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round))
            }
            val path = Path()
            points.forEachIndexed { i, p -> if (i == 0) path.moveTo(x(p.ts), y(p.equity)) else path.lineTo(x(p.ts), y(p.equity)) }
            drawPath(path, equityColor, style = Stroke(width = 2.5.dp.toPx(), cap = StrokeCap.Round))
        }
        Text(Format.money(min, quote), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(6.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Legend(equityColor, stringResource(R.string.chart_portfolio))
            Spacer(Modifier.width(16.dp))
            Legend(Gold, stringResource(R.string.chart_benchmark))
        }
    }
}

@Composable
private fun Legend(color: Color, text: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(10.dp).clip(CircleShape).background(color))
        Spacer(Modifier.width(6.dp))
        Text(text, style = MaterialTheme.typography.labelMedium)
    }
}

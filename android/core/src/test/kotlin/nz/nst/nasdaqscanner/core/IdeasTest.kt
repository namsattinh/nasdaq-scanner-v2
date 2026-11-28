package nz.nst.nasdaqscanner.core

import org.junit.Test
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue

class IdeasTest {
    private val sample = """
    {"session_date":"2026-11-20","horizon":"5","buy":[],"sell":[{"rank":1,"symbol":"SSS","decision":"SELL","action":"SELL ALL",
     "priority":3,"risk":30,"risk_level":"MEDIUM","official":false,"one_line":"Risk to the position: failed setup","owned":true,
     "shares":1.5,"unrealised_pct":-0.05}],"hold":[],
     "shadow_counts":{"buy":2,"sell":1,"hold":0},"official_counts":{"buy":0,"sell":0,"hold":0},
     "sort_options":{"buy":[{"key":"risk_adjusted","label":"Risk-adjusted expected return","enabled":false,"reason":"needs validation"},
                            {"key":"strength","label":"Signal strength","enabled":true}]},
     "sort_applied":{"buy":"strength"},"portfolio":{"held":2,"stale":false},
     "validation":{"backtest_run":null,"status":{"buy":{"verdict":"INSUFFICIENT EVIDENCE","validated":false}}},
     "costs":{"round_trip_pct":0.0296},"unknown_future_field":1}
    """.trimIndent()

    @Test fun decodesIdeasAndIgnoresUnknownFields() {
        val r = ScannerJson.decodeFromString(IdeasResponse.serializer(), sample)
        assertEquals("SELL ALL", Ideas.badge(r.sell[0]))
        assertEquals(1.5, r.sell[0].shares)
        assertNull(r.sell[0].expectedNetReturn)
        assertFalse(r.validation!!.status["buy"]!!.validated)
        assertEquals(0.0296, r.costs!!.roundTripPct)
    }

    @Test fun disabledSortFallsBackToServerDefault() {
        val r = ScannerJson.decodeFromString(IdeasResponse.serializer(), sample)
        val opts = r.sortOptions["buy"]!!
        assertEquals("strength", Ideas.effectiveSort("risk_adjusted", opts, r.sortApplied["buy"]))
        assertEquals("strength", Ideas.effectiveSort("strength", opts, "x"))
    }

    @Test fun emptyTextIsHonest() {
        val r = ScannerJson.decodeFromString(IdeasResponse.serializer(), sample)
        assertTrue(Ideas.emptyText(r, "BUY", false).contains("2 unvalidated"))
        val none = r.copy(portfolio = IdeasPortfolio(held = 0))
        assertTrue(Ideas.emptyText(none, "HOLD", false).contains("No holdings"))
        assertTrue(Ideas.emptyText(r.copy(emptyReason = "no research states yet"), "BUY", true).contains("no research"))
    }

    @Test fun topNLimits() {
        assertEquals(0, Ideas.limitFor(0)); assertEquals(5, Ideas.limitFor(5)); assertEquals(5000, Ideas.limitFor(99999))
        assertEquals("All", Ideas.topLabel(0)); assertEquals("Top 10", Ideas.topLabel(10))
    }

    @Test fun decodesDetailAndPortfolio() {
        val d = ScannerJson.decodeFromString(IdeaDetail.serializer(), """
          {"symbol":"AAA","decision":"BUY","official":false,"plain":{"why":["x"],"potential":"not shown"},
           "trade_activity":{"executed_trades":1200,"relative_trade_count":2.1,"note":"NOT orders"},
           "pressure":{"order_flow_imbalance":null},"levels":{"targets":[{"label":"1R scenario","price":55.5}],"reward_risk":2.0}}
        """)
        assertEquals(1200.0, d.tradeActivity!!.executedTrades); assertEquals(2.0, d.levels!!.rewardRisk)
        assertNull(d.pressure!!.orderFlowImbalance)
        val p = ScannerJson.decodeFromString(PortfolioResponse.serializer(), """
          {"positions":[{"symbol":"AAA","shares":6.5,"avg_cost":20.86,"market_value":null,"held":true}],"held_symbols":["AAA"],"stale":false}
        """)
        assertNull(p.positions[0].marketValue); assertTrue(p.positions[0].held)
    }
}

class IdeaAlertSeverityTest {
    @Test fun ideaSellIsCritical() {
        val a = ScannerJson.decodeFromString(kotlinx.serialization.builtins.ListSerializer(Alert.serializer()), """
          [{"id":1,"created_at":"2026-11-27T00:00:00Z","symbol":"SSS","kind":"idea","session_date":"2026-11-26","bar_ts":"2026-11-26T21:00:00Z",
            "feed":"sip","quality":"normal","suppressed":false,"details":{"decision":"SELL","action":"SELL ALL"}},
           {"id":2,"created_at":"2026-11-27T00:00:00Z","symbol":"AAA","kind":"idea","session_date":"2026-11-26","bar_ts":"2026-11-26T21:00:00Z",
            "feed":"sip","quality":"normal","suppressed":false,"details":{"decision":"BUY"}}]
        """)
        assertEquals(Severity.CRITICAL, AlertRules.severity(a[0]))
        assertEquals(Severity.WARNING, AlertRules.severity(a[1]))
    }
}

class DynamicStateTest {
    private fun row(sym: String, d: String) = IdeaRow(symbol = sym, decision = d)

    @Test fun exclusiveCheck() {
        val ok = IdeasResponse(buy = listOf(row("A", "BUY")), watch = listOf(row("B", "WATCH")))
        assertTrue(Ideas.isExclusive(ok))
        assertTrue(!Ideas.isExclusive(ok.copy(watch = listOf(row("A", "WATCH")))))
        assertEquals("B", Ideas.list(ok, "WATCH").single().symbol)
    }

    @Test fun timelineLabels() {
        assertEquals("WATCH → BUY", Ideas.transitionLabel(Transition(at = "t", prevState = "WATCH", newState = "BUY")))
        assertEquals("HOLD → SELL (REDUCE)", Ideas.transitionLabel(Transition(at = "t", prevState = "HOLD", newState = "SELL", action = "REDUCE")))
        assertEquals("SELL → Position closed", Ideas.transitionLabel(Transition(at = "t", prevState = "SELL", newState = "POSITION CLOSED")))
    }

    @Test fun ideaNotificationsFollowTypeAndValidationSettings() {
        val json = """[{"id":1,"created_at":"2026-11-27T00:00:00Z","symbol":"AAA","kind":"idea","session_date":"2026-11-26",
          "bar_ts":"2026-11-26T21:00:00Z","feed":"sip","quality":"normal","suppressed":false,
          "details":{"transition":"strength_change","validated":false}},
          {"id":2,"created_at":"2026-11-27T00:00:00Z","symbol":"BBB","kind":"idea","session_date":"2026-11-26",
          "bar_ts":"2026-11-26T21:00:00Z","feed":"sip","quality":"normal","suppressed":false,
          "details":{"transition":"hold_to_sell","validated":false}}]"""
        val a = ScannerJson.decodeFromString(kotlinx.serialization.builtins.ListSerializer(Alert.serializer()), json)
        val s = AlertSettings(notificationsEnabled = true, quietEnabled = false, cooldownMinutes = 0)
        val noon = java.time.LocalTime.NOON
        assertEquals(AlertRules.Skip.KIND, AlertRules.skipReason(a[0], s, noon, 0, emptySet(), emptyMap()))   // type off by default
        assertNull(AlertRules.skipReason(a[1], s, noon, 0, emptySet(), emptyMap()))
        assertEquals(Severity.CRITICAL, AlertRules.severity(a[1]))
        assertEquals(AlertRules.Skip.KIND, AlertRules.skipReason(a[1], s.copy(ideaExperimental = false), noon, 0, emptySet(), emptyMap()))
    }
}

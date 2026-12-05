package nz.nst.nasdaqscanner.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SetupsTest {
    private fun row(sym: String, state: String?, bull: Double?, risk: Double?) =
        SetupRow(symbol = sym, state = state, bullish = bull, risk = risk)

    @Test fun groupsAndTopOpportunities() {
        val rows = listOf(row("A", "BULLISH SETUP", 80.0, 10.0), row("B", "BULLISH SETUP", 90.0, 55.0),
            row("C", "SETUP FORMING", 60.0, 5.0), row("D", "CHASE RISK", 99.0, 20.0), row("E", "AVOID", 40.0, 70.0),
            row("F", "EARLY WATCH", 30.0, 0.0))
        assertEquals(listOf("A", "C"), States.topOpportunities(rows).map { it.symbol })   // B too risky, D chase
        assertEquals(listOf("D", "E"), States.inGroup(rows, States.RISK).map { it.symbol })
        assertEquals(listOf("F", "C"), States.inGroup(rows, States.EARLY).map { it.symbol })
        assertNotNull(States.info("BULLISH SETUP")); assertNull(States.info("NOPE"))
    }

    @Test fun positionSizerNoDefaultsAndGapNote() {
        assertNull(PositionSizer.size(null, 1.0, 10.0, 9.0))                 // nothing assumed
        assertNull(PositionSizer.size(10_000.0, 1.0, 10.0, 10.5))            // stop above entry
        val r = PositionSizer.size(10_000.0, 1.0, 10.0, 9.5)!!
        assertEquals(200L, r.shares); assertEquals(100.0, r.maxLoss, 1e-9); assertEquals(20.0, r.positionPctOfCapital, 1e-9)
        assertTrue(r.gapNote.contains("gap"))
        assertEquals(2.0, PositionSizer.rewardRisk(10.0, 9.5, 11.0)!!, 1e-9)
        assertNull(PositionSizer.rewardRisk(10.0, 9.5, 9.8))
    }

    @Test fun parsesSetupsApi() {
        val json = """{"session_date":"2026-11-27","setup_version":"x1","counts":{"BULLISH SETUP":2},
          "rows":[{"symbol":"AAA","state":"BULLISH SETUP","since":"2026-11-26","age":2,"bullish":70.4,"bearish":1.2,
          "risk":8.0,"strength":82.3,"price":32.4,"change_pct":0.07,"rvol":4.4,"score":83.3,
          "detail":{"state":{"state":"BULLISH SETUP","supporting":["close above the 20-session high"],"contradicting":[],
          "risks":[],"chase_risk":{"price":36.0,"sma20":32.0,"distance_pct":0.125,"extension_atr":3.2,"risk_level":"HIGH",
          "guidance":"Wait for a pullback toward SMA20; avoid chasing at this extended price."},
          "invalidation":"a close back below the breakout level invalidates it","invalidation_level":30.6,
          "unavailable_data":["quote/spread"],"validation":"NOT VALIDATED (research label)","previous_state":null},
          "scores":{"version":"x1","bullish":70.4,"bearish":1.2,"risk":8.0,"strength":82.3,"coverage":1.0},
          "flags":{"breakout_confirmation":true,"atr14":0.5,"available":true}}}],"note":"EXPERIMENTAL"}"""
        val r = ScannerJson.decodeFromString(SetupsResponse.serializer(), json)
        val d = r.rows.single().detail!!
        assertEquals(30.6, d.state!!.invalidationLevel!!, 1e-9)
        assertEquals(36.0, d.state!!.chaseRisk!!.price!!, 1e-9)
        assertEquals(0.125, d.state!!.chaseRisk!!.distancePct!!, 1e-9)
        assertEquals("HIGH", d.state!!.chaseRisk!!.riskLevel)
        assertEquals(listOf("breakout_confirmation"), SetupBlock(d.flags, d.scores, d.state).activeFlags())
        assertEquals(0.5, SetupBlock(d.flags).flagValue("atr14")!!, 1e-9)
    }
}

package com.cover100.buddy

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BuddyUrlConfigTest {

    @Test
    fun normalizeUrl_addsHttpSchemeForBareHostAndIp() {
        assertEquals("http://buddy.local", BuddyUrlConfig.normalizeUrl("buddy.local"))
        assertEquals("http://192.168.50.126", BuddyUrlConfig.normalizeUrl("192.168.50.126"))
        assertEquals("http://192.168.50.126:8080", BuddyUrlConfig.normalizeUrl("192.168.50.126:8080"))
    }

    @Test
    fun normalizeUrl_stripsDefaultPortAndRootSlash() {
        assertEquals("http://buddy.local", BuddyUrlConfig.normalizeUrl("http://buddy.local/"))
        assertEquals("http://buddy.local", BuddyUrlConfig.normalizeUrl("http://buddy.local:80/"))
        assertEquals("https://buddy.example", BuddyUrlConfig.normalizeUrl("https://buddy.example:443/"))
    }

    @Test
    fun normalizeUrl_rejectsBlankAndUnsafeSchemes() {
        assertNull(BuddyUrlConfig.normalizeUrl(""))
        assertNull(BuddyUrlConfig.normalizeUrl("   "))
        assertNull(BuddyUrlConfig.normalizeUrl("javascript:alert(1)"))
        assertNull(BuddyUrlConfig.normalizeUrl("file:///etc/passwd"))
        assertNull(BuddyUrlConfig.normalizeUrl("data:text/html,hi"))
        assertNull(BuddyUrlConfig.normalizeUrl("http://buddy local"))
    }

    @Test
    fun isMdnsUrl_detectsLocalHostsOnly() {
        assertTrue(BuddyUrlConfig.isMdnsUrl("http://buddy.local"))
        assertTrue(BuddyUrlConfig.isMdnsUrl("BUDDY.LOCAL"))
        assertFalse(BuddyUrlConfig.isMdnsUrl("http://192.168.50.126"))
        assertFalse(BuddyUrlConfig.isMdnsUrl("http://example.com"))
    }

    @Test
    fun buildUrlFromHostPort_omitsPort80() {
        assertEquals("http://192.168.50.126", BuddyUrlConfig.buildUrlFromHostPort("192.168.50.126", 80))
        assertEquals("http://192.168.50.126:8080", BuddyUrlConfig.buildUrlFromHostPort("192.168.50.126", 8080))
    }

    @Test
    fun chooseFallbackUrl_prefersDiscoveredIpOverStaticFallback() {
        assertEquals(
            "http://192.168.50.99",
            BuddyUrlConfig.chooseFallbackUrl("http://buddy.local", "http://192.168.50.99")
        )
        assertEquals(
            BuddyUrlConfig.FALLBACK_IP_URL,
            BuddyUrlConfig.chooseFallbackUrl("http://buddy.local", null)
        )
        assertEquals(
            BuddyUrlConfig.FALLBACK_IP_URL,
            BuddyUrlConfig.chooseFallbackUrl("http://192.168.50.99", "http://192.168.50.99")
        )
    }
}

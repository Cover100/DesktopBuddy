package com.cover100.buddy

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class FormStoreTest {

    @get:Rule
    val tempFolder = TemporaryFolder()

    @Test
    fun readStateReturnsEmptyWhenUninitialised() {
        val store = FormStore(tempFolder.newFolder("fresh"))
        assertEquals("", store.readState())
    }

    @Test
    fun writeAndReadStatePersistsAcrossInstances() {
        val dir = tempFolder.newFolder("persist")
        val store1 = FormStore(dir)
        val payload = """{"v":1,"profiles":[{"id":"p1","name":"Cody"}]}"""
        assertTrue(store1.writeState(payload))

        val store2 = FormStore(dir)
        assertEquals(payload, store2.readState())
    }

    @Test
    fun overwriteCreatesBackupAndUpdatesPrimary() {
        val dir = tempFolder.newFolder("overwrite")
        val store = FormStore(dir)
        val v1 = """{"v":1,"count":1}"""
        val v2 = """{"v":1,"count":2}"""
        assertTrue(store.writeState(v1))
        assertTrue(store.writeState(v2))

        assertEquals(v2, store.readState())
        assertTrue(File(dir, "${FormStore.STATE_FILE_NAME}.bak").isFile)
        assertFalse(File(dir, "${FormStore.STATE_FILE_NAME}.tmp").exists())
    }

    @Test
    fun corruptPrimaryRecoversFromBackup() {
        val dir = tempFolder.newFolder("recover")
        val store = FormStore(dir)
        val v1 = """{"v":1,"profiles":[{"id":"p1","name":"Cody"}]}"""
        val v2 = """{"v":1,"profiles":[{"id":"p1","name":"Cody"},{"id":"p2","name":"Alex"}]}"""
        assertTrue(store.writeState(v1))
        assertTrue(store.writeState(v2))

        File(dir, FormStore.STATE_FILE_NAME).writeText("TRUNCATED_CORRUPT")
        assertEquals(v1, store.readState())
    }

    @Test
    fun rejectsNonObjectPayloads() {
        val store = FormStore(tempFolder.newFolder("invalid"))
        assertFalse(store.writeState(""))
        assertFalse(store.writeState("   "))
        assertFalse(store.writeState("[1,2,3]"))
        assertEquals("", store.readState())
    }
}

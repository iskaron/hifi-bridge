package net.cativa.apps.hifi_bridge

import java.io.ByteArrayInputStream
import java.io.File
import java.nio.file.Files
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The pure parts of the owner app's file actions: names, containment of what may be discarded, the size cap, the sweep. */
class FileActionsTest {
    @Test
    fun namesLoseTheirPathAndControlCharacters() {
        assertEquals("update.raucb", FileNames.clean("/storage/emulated/0/Download/update.raucb"))
        assertEquals("passwd", FileNames.clean("../../etc/passwd"))
        assertEquals("evil.json", FileNames.clean("C:\\temp\\evil.json"))
        assertEquals("ab", FileNames.clean("a\u0000b"))
        assertEquals("ab.json", FileNames.clean("a\r\nb.json"))
        assertEquals("hidden", FileNames.clean(".hidden"))
        assertEquals("file", FileNames.clean(""))
        assertEquals("file", FileNames.clean(null))
        assertEquals("file", FileNames.clean("/"))
        assertEquals(80, FileNames.clean("x".repeat(300)).length)
        assertEquals("Größe-ü.json", FileNames.clean("Größe-ü.json"))
    }

    @Test
    fun onlyFilesInsideTheCacheFolderMayBeDiscarded() {
        val root = Files.createTempDirectory("files").toFile()
        val dir = File(root, FileNames.DIR).apply { mkdirs() }
        val inside = File(dir, "a.bin").apply { writeText("x") }
        val outside = File(root, "secret.txt").apply { writeText("x") }
        assertTrue(FileNames.isInside(dir, inside))
        assertFalse(FileNames.isInside(dir, outside))
        assertFalse(FileNames.isInside(dir, File(dir, "../secret.txt")))
        assertFalse(FileNames.isInside(dir, dir))
        val link = File(dir, "link.bin")
        Files.createSymbolicLink(link.toPath(), outside.toPath())
        assertFalse(FileNames.isInside(dir, link))
        root.deleteRecursively()
    }

    @Test
    fun theCopyStopsAtTheCap() {
        val dir = Files.createTempDirectory("copy").toFile()
        val out = File(dir, "o.bin")
        assertEquals(10L, FileNames.copyCapped(ByteArrayInputStream(ByteArray(10)), out, 10))
        assertEquals(10L, out.length())
        assertEquals(-1L, FileNames.copyCapped(ByteArrayInputStream(ByteArray(11)), out, 10))
        dir.deleteRecursively()
    }

    @Test
    fun theSweepRemovesLeftovers() {
        val cache = Files.createTempDirectory("cache").toFile()
        val dir = File(cache, FileNames.DIR).apply { mkdirs() }
        File(dir, "old.bin").writeText("x")
        File(cache, "keep.txt").writeText("x")
        FileNames.sweep(cache)
        assertEquals(0, dir.listFiles()!!.size)
        assertTrue(File(cache, "keep.txt").exists())
        cache.deleteRecursively()
    }

    @Test
    fun aPickerWithoutAStreamIsUnreadableNotTooLarge() {
        val out = File.createTempFile("pick", ".bin")
        try {
            assertEquals("unreadable", FileNames.pickError(null, out, 10))
            assertEquals("too_large", FileNames.pickError(ByteArrayInputStream(ByteArray(11)), out, 10))
            assertEquals(null, FileNames.pickError(ByteArrayInputStream(ByteArray(10)), out, 10))
            assertEquals(10L, out.length())
        } finally {
            out.delete()
        }
    }
}

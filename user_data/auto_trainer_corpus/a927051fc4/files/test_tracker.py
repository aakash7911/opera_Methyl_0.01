import tempfile
import unittest
from pathlib import Path
from database import BookVaultDatabase
from tracker import ReadingTrackerService

class TestReadingTracker(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test_books.db")
        self.db = BookVaultDatabase(db_path=self.db_path)
        self.service = ReadingTrackerService(db=self.db)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_add_progress_and_complete_book(self) -> None:
        book_id = self.service.add_new_book("পথের পাঁচালী", "বিভূতিভূষণ বন্দ্যোপাধ্যায়", 200)
        mid = self.service.log_progress(book_id, 100)
        self.assertEqual(mid["status"], "reading")
        self.assertEqual(mid["completion_pct"], 50.0)

        done = self.service.log_progress(book_id, 250)
        self.assertEqual(done["current_page"], 200)
        self.assertEqual(done["status"], "completed")
        self.assertEqual(done["completion_pct"], 100.0)

    def test_notes_and_cascade_delete(self) -> None:
        book_id = self.service.add_new_book("শেষের কবিতা", "রবীন্দ্রনাথ ঠাকুর", 150)
        self.service.save_note(book_id, 12, "অমিত ও লাবণ্যের প্রথম সংলাপের নোট।")
        self.service.save_note(book_id, 45, "শিলং পাহাড়ের বর্ণনা।")

        notes = self.service.view_book_notes(book_id)
        self.assertEqual(len(notes), 2)
        self.assertEqual(notes[0]["page_number"], 12)

        self.service.remove_book(book_id)
        self.assertEqual(self.db.get_notes_for_book(book_id), [])

if __name__ == "__main__":
    unittest.main()

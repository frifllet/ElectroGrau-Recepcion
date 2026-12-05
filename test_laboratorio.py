import sqlite3
import unittest
import laboratorio as lab

class LaboratorioTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        lab.inicializar_laboratorio(self.db)

    def tearDown(self):
        self.db.close()

    def test_crear_buscar_revisar(self):
        datos = {"titulo":"Caso de prueba", "marca":"BMW", "modelo":"525d",
                 "plataforma":"E60", "documentacion_pendiente":"Foto de prueba"}
        item = lab.guardar(self.db, datos)
        self.assertEqual(item["numero"], "LAB-000001")
        self.assertEqual(len(lab.buscar(self.db, "BMW 525 diésel E60")), 1)
        datos.update(estado="verificado", documentacion_pendiente="")
        lab.guardar(self.db, datos, item["id"])
        self.assertEqual(lab.obtener(self.db, item["id"])["estado"], "verificado")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM lab_revisiones").fetchone()[0], 2)

    def test_validacion(self):
        for datos in ({}, {"titulo":"Prueba","estado":"inventado"}, {"titulo":123}):
            with self.assertRaises(ValueError):
                lab.guardar(self.db, datos)
        self.assertEqual(lab.buscar(self.db), [])

if __name__ == "__main__":
    unittest.main()

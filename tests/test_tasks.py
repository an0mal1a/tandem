"""Tareas en segundo plano: el proceso apunta por dónde va y la bandeja lo enseña arriba y donde se lanzó."""
import logging
import os

import prospecting_bot
import tasks
from test_bandeja_libre import client_for
from test_crm import setup  # noqa: F401  (setup es un fixture)


def test_lifecycle_and_lost_processes(setup):
    queue, manager, lead = setup
    tracker = manager.tasks
    created = tracker.create("lote", "", origin="/lotes")
    assert tracker.get(created)["status"] == "queued" and tracker.get(created)["label"] == "Lote de prospección"
    assert tracker.start("lote", task_id=created) == created
    tracker.report(created, "Revisando webs · Can Xumeu", 3, 45)
    row = tracker.get(created)
    assert row["active"] and row["status"] == "running" and row["percent"] == 7 and row["pid"] == os.getpid()
    tracker.end(created, True, "45 webs revisadas.")
    row = tracker.get(created)
    assert not row["active"] and row["summary"] == "45 webs revisadas." and row["status_label"] == "Terminada"
    # Sin id (cron, terminal) se crea sola. Un proceso muerto no se queda «en marcha».
    orphan = tracker.start("revisor", "Revisor IA · Can Xumeu", lead)
    with manager.connect() as conn:
        conn.execute("UPDATE tasks SET pid = 2147483646 WHERE id = ?", (orphan,))
    row = tracker.get(orphan)
    assert row["status"] == "failed" and row["error"] == tasks.LOST
    # Una tarea creada que nunca arranca se da por perdida pasado un rato.
    stuck = tracker.create("analisis")
    with manager.connect() as conn:
        conn.execute("UPDATE tasks SET started_at = '2020-01-01T00:00:00Z' WHERE id = ?", (stuck,))
    assert tracker.get(stuck)["error"] == tasks.NOT_STARTED
    assert [r["id"] for r in tracker.recent(lead_id=lead)] == [orphan]
    assert tracker.recent(seconds=60) and not tracker.active()


def test_bot_reports_and_closes_its_task(setup, monkeypatch):
    queue, manager, lead = setup
    created = manager.tasks.create("analisis", "", origin="/lotes")
    monkeypatch.setenv(tasks.ENV, str(created))
    assert prospecting_bot.main(["--data-dir", str(queue.root), "--accounts-dir", str(queue.root.parent / "cuentas"), "worker"]) == 0
    row = manager.tasks.get(created)
    assert row["status"] == "done" and row["summary"] == "No había análisis en cola."

    # Un fallo guarda el último aviso del registro como motivo.
    def broken(args, queue, settings):
        tasks.report("Revisor IA · Can Xumeu", 1, 2)
        logging.getLogger("prospecting").warning("El revisor no responde.")
        return 1

    monkeypatch.delenv(tasks.ENV)
    monkeypatch.setitem(prospecting_bot.TASKS, "review", ("revisor", broken))
    assert prospecting_bot.main(["--data-dir", str(queue.root), "--accounts-dir", str(queue.root.parent / "cuentas"), "review", "--lead", lead]) == 1
    row = manager.tasks.recent(lead_id=lead)[0]
    assert row["label"] == "Revisor IA · Can Xumeu" and row["status"] == "failed"
    assert row["error"] == "El revisor no responde." and row["done"] == 1 and row["total"] == 2


def test_inbox_shows_tasks_on_top_and_where_launched(setup, monkeypatch):
    queue, manager, lead = setup
    launched = []
    client, token = client_for(queue, spawner=launched.append)
    assert 'class="taskbar-frame"' not in client.get("/").data.decode()

    client.post(f"/lead/{lead}/revisar", data={"token": token})
    assert launched == [("review", "--lead", lead, "--no-enqueue")]
    task = manager.tasks.recent(lead_id=lead)[0]
    assert task["label"] == "Revisor IA · Can Xumeu" and task["origin"] == f"/lead/{lead}"
    manager.tasks.start("revisor", task_id=task["id"])
    manager.tasks.report(task["id"], "Revisor IA · Can Xumeu", 0, 1)

    page = client.get(f"/lead/{lead}").data.decode()
    assert 'class="taskbar-frame"' in page and f'/tareas/barra?lead={lead}' in page
    bar = client.get(f"/tareas/barra?lead={lead}")
    assert "frame-ancestors 'self'" in bar.headers["Content-Security-Policy"]
    html = bar.data.decode()
    assert 'http-equiv="refresh"' in html and "Revisor IA · Can Xumeu" in html and "0/1" in html
    top = client.get("/tareas/barra").data.decode()
    assert 'class="taskline is-running"' in top and 'target="_top"' in top

    manager.tasks.end(task["id"], True, "1 ficha: 1 a analizar.")
    html = client.get(f"/tareas/barra?lead={lead}").data.decode()
    assert 'http-equiv="refresh"' not in html and "1 ficha: 1 a analizar." in html
    assert f'href="/lead/{lead}"' in html  # «Recargar para ver el resultado» vuelve a la ficha
    assert "1 ficha: 1 a analizar." in client.get("/tareas").data.decode()
    assert client.get("/tareas/barra?lead=nope").status_code == 404

    # Un trabajador de la cola no se apunta dos veces si ya hay un proceso con el bloqueo.
    monkeypatch.setenv("TANDEM_ALLOW_CLI", "1")
    manager.tasks.start("lote")
    before = len(manager.tasks.recent(limit=50))
    client.post(f"/lead/{lead}/analizar", data={"token": token})
    assert launched[-1] == ("worker",) and len(manager.tasks.recent(limit=50)) == before


def test_paused_queue_is_explained_instead_of_finished(setup, monkeypatch):
    """Un análisis que falla pausa la cola: lo que se encola después espera y hay que decirlo, no «terminada»."""
    from test_social import add_lead
    queue, manager, lead = setup
    manager.enqueue(lead, "manual")
    job = manager.next_job()
    manager.finish_job(job["id"], False, "El análisis superó 30 minutos.")
    other = add_lead(queue, manager)
    assert manager.enqueue(other, "manual")
    pause = manager.analysis_pause()
    assert pause["name"] == "Can Xumeu" and pause["pending"] == 1 and "30 minutos" in pause["error"]

    created = manager.tasks.create("analisis", "", origin="/lotes")
    monkeypatch.setenv(tasks.ENV, str(created))
    assert prospecting_bot.main(["--data-dir", str(queue.root), "--accounts-dir", str(queue.root.parent / "cuentas"), "worker"]) == 0
    row = manager.tasks.get(created)
    assert row["status"] == "paused" and row["status_label"] == "En pausa" and not row["active"] and not row["error"]
    assert "No ha empezado ninguno de los 1 en cola" in row["summary"] and "Can Xumeu" in row["summary"]
    assert "Saltar el fallo y continuar" in row["summary"]
    monkeypatch.delenv(tasks.ENV)

    launched = []
    monkeypatch.setenv("TANDEM_ALLOW_CLI", "1")
    client, token = client_for(queue, spawner=launched.append)
    top = client.get("/tareas/barra").data.decode()
    assert "en pausa" in top and "falló Can Xumeu" in top and "/lotes/analisis" in top and 'http-equiv="refresh"' not in top
    assert "taskbar-frame" in client.get("/").data.decode()  # la pausa se ve arriba aunque no haya tareas recientes
    card = client.get(f"/tareas/barra?lead={other}").data.decode()
    assert "En pausa" in card and "no empieza todavía" in card and "Ir a la cola de análisis" in card
    here = client.get("/tareas/barra?sitio=1").data.decode()
    assert here.count("taskcard-head") == 1 and "1 esperando" in here  # la pausa sustituye al aviso del intento
    assert "1 esperando" in client.get("/tareas").data.decode()
    # Encolar otro con la cola en pausa no lanza un trabajador que no haría nada: lo explica.
    third = add_lead(queue, manager, "Can Tercero")
    response = client.post(f"/lead/{third}/analizar", data={"token": token}, follow_redirects=True)
    assert "no empieza todavía" in response.data.decode() and launched == []
    # Al saltar el fallo, la cola sigue y la pausa desaparece.
    client.post("/lotes/analisis", data={"token": token, "accion": "saltar", "trabajo": job["id"]})
    assert manager.analysis_pause() is None and launched == [("worker", "--wait")]
    assert "en pausa" not in client.get("/tareas/barra").data.decode()

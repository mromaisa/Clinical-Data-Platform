"""Start: uvicorn api:app --app-dir src   (data folder: DATA_DIR, default "data")"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

import queries
from run import ensure_database

state = {}


@asynccontextmanager
async def lifespan(app):
    ensure_database(os.environ.get("DATA_DIR", "data"))
    state["db"] = duckdb.connect(queries.DB, read_only=True)
    yield
    state["db"].close()


app = FastAPI(title="Mini Clinical Data Platform", lifespan=lifespan)


@app.get("/")
def page():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/values")
def values():
    found = queries.available(state["db"].cursor())
    found["hba1c"] = [(band, "%") for band in queries.HBA1C_BANDS]
    return found


@app.get("/research")
def research():
    return {"result": queries.research_answer(state["db"].cursor())}


@app.get("/count")
def count(filter: list[str] = Query()):
    """Patients matching all filters, e.g. ?filter=drug=metformin&filter=lab=4548-4"""
    pairs = [tuple(f.split("=", 1)) for f in filter]
    try:
        if any(len(p) != 2 for p in pairs):
            raise ValueError("write each filter as kind=value")
        return {"result": queries.cohort(state["db"].cursor(), pairs)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
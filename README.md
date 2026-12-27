# FactoryFlow

A simplified manufacturing workflow platform built with microservices, containers and CI/CD.

Production runs in dependent stages. FactoryFlow takes each order through them: it reserves
material, allocates machines, runs stages in sequence, inspects each one and reworks defective units.

## Services
- **Product:** specifications, materials and stages
- **Production:** orders and workflow
- **Machine:** availability and breakdowns
- **Quality:** simulated inspections
- **Inventory:** raw material stock
- **Scheduling:** order priority and timeline
- **Frontend:** dashboard and API gateway (nginx)

## Tech
Python (FastAPI), SQLite, HTML/CSS/JavaScript, Docker, GitHub Actions, Render

## Run locally
    docker compose up -d --build --wait

Open http://localhost:8080

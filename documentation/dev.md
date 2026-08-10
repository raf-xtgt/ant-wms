## Run the backend
```
source venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

## Get the ngrok forwarder
```
ngrok http 8000
```

## Run the frontend
```
npm run dev
```

## Datahub changes
to start or restart the server
```
datahub docker quickstart          # restart
```

to login to the portal
```
datahub init --username datahub --password datahub
```

to stop the server
```
datahub docker quickstart --stop   # stop containers, keep data
```

to full reset and wipe all metadata
```
datahub docker nuke                # full reset, wipes all metadata

```

## to start from scratch during retesting
```
datahub docker quickstart --stop
datahub docker nuke        
datahub docker quickstart  
datahub init --username datahub --password datahub
-- get the datahub env token and paste to the .env file 
python -m app.scripts.bootstrap_datahub
python -m app.scripts.seed_demo_data

```

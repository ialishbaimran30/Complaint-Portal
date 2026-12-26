"""Portable Railway start commands; no shell interpolation or secrets in argv."""
import os
import sys

if __name__ == '__main__':
    mode=sys.argv[1] if len(sys.argv)>1 else 'web'
    if mode=='worker':
        import asyncio
        from staff.escalation import deadline_worker
        asyncio.run(deadline_worker())
    elif mode=='web':
        import uvicorn
        uvicorn.run('main:app',host='0.0.0.0',port=int(os.getenv('PORT','8000')))
    else:
        raise SystemExit('Usage: python deploy.py web|worker')

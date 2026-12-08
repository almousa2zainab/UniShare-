"""Admin portal tests: Flask test client and disposable SQLite database copy."""
import os
import sqlite3
import tempfile
import sys
from uuid import uuid4
from unittest.mock import patch
from flask import template_rendered
import app as uni
from contextlib import closing

results = []

def check(cid, desc, cond):
    results.append(bool(cond))
    print(f"{cid}  {'PASS' if cond else 'FAIL'}  {desc}")

def run(db):
    def q(sql, p=()):
        with closing(sqlite3.connect(db)) as con:
            return con.execute(sql, p).fetchall()

    ids = {role: q('SELECT UserID FROM User WHERE Role=? ORDER BY UserID', (role,)) for role in ('Admin','Staff','Student')}
    if not all(ids.values()):
        raise RuntimeError('Test database must contain an Admin, Staff and Student account.')
    def client(role=None):
        c = uni.app.test_client()
        if role:
            with c.session_transaction() as s:
                s['user_id'], s['name'], s['role'] = ids[role][0][0], 'Tester', role
        return c
    a = client('Admin')
    captured = []
    def grab(sender, template, context, **kw):
        captured.append(context)
    def get(path):
        captured.clear()
        with template_rendered.connected_to(grab, uni.app):
            r = a.get(path)
        return r, captured[-1] if captured else {}
    def redirect_login(r):
        return r.status_code == 302 and r.headers.get('Location','').endswith('/')
    r, ctx = get('/admin')
    check('AD-01','Admin dashboard opens (200)',r.status_code == 200)
    pages = ['/admin','/admin/resources','/admin/resources/add','/admin/resources/edit/1','/admin/transactions','/admin/users']
    check('AD-02','Guest, Student and Staff blocked from admin pages',all(redirect_login(client(role).get(p)) for role in (None,'Student','Staff') for p in pages))
    expected = dict(available_resources=q("SELECT count(*) FROM Equipment WHERE Status='Available'")[0][0], currently_borrowed=q("SELECT count(*) FROM BorrowingRecord WHERE BorrowStatus='Borrowed'")[0][0], printed_reports=q("SELECT count(*) FROM Equipment WHERE Category='Printed AI / CS graduation reports'")[0][0], resource_types=q('SELECT count(DISTINCT Category) FROM Equipment')[0][0])
    check('AD-03','Dashboard counters match database',all(ctx.get(k)==v for k,v in expected.items()))
    r, ctx = get('/admin/resources')
    check('AD-04','Resource list contains all database resources',r.status_code==200 and [x['EquipmentID'] for x in ctx.get('resources',[])]==[x[0] for x in q('SELECT EquipmentID FROM Equipment ORDER BY EquipmentID')])
    check('AD-05','Add resource form opens',a.get('/admin/resources/add').status_code==200)
    token=uuid4().hex[:12].upper()
    good=dict(name='Admin Test '+token,category='Motors',description='test',academic_year='',rfid=token)
    r=a.post('/admin/resources/add',data=good)
    rows=q('SELECT EquipmentID,Status,UploadedBy FROM Equipment WHERE EquipmentRFID=?',(token,))
    check('AD-06','Valid add saves Available resource with admin ID',r.status_code==302 and len(rows)==1 and rows[0][1:]==('Available',ids['Admin'][0][0]))
    if not rows: raise RuntimeError('Cannot continue resource tests: test resource was not created.')
    eid=rows[0][0]; edit=f'/admin/resources/edit/{eid}'; delete=f'/admin/resources/delete/{eid}'
    before=q('SELECT count(*) FROM Equipment')[0][0]
    r=a.post('/admin/resources/add',data={**good,'name':' ','rfid':token+'B'})
    check('AD-07','Blank resource name rejected without insertion',r.status_code<500 and q('SELECT count(*) FROM Equipment')[0][0]==before)
    before=q('SELECT count(*) FROM Equipment')[0][0]
    r=a.post('/admin/resources/add',data={**good,'name':'Duplicate '+token})
    check('AD-08','Duplicate RFID rejected without server error or insertion',r.status_code<500 and q('SELECT count(*) FROM Equipment')[0][0]==before)
    check('AD-09','Edit resource form opens',a.get(edit).status_code==200)
    changed={**good,'name':'Edited '+token,'description':'updated','status':'Available'}
    r=a.post(edit,data=changed)
    check('AD-10','Valid edit saves name and description',r.status_code==302 and q('SELECT EquipmentName,Description FROM Equipment WHERE EquipmentID=?',(eid,))==[(changed['name'],'updated')])
    for cid,status in [('AD-11','Maintenance'),('AD-12','Available')]:
        r=a.post(edit,data={**changed,'status':status})
        check(cid,'Change resource status to '+status,r.status_code==302 and q('SELECT Status FROM Equipment WHERE EquipmentID=?',(eid,))==[(status,)])
    r=a.post(edit,data={**changed,'status':'Borrowed'})
    check('AD-13','Manual borrowing blocked (403)',r.status_code==403 and q('SELECT Status FROM Equipment WHERE EquipmentID=?',(eid,))==[('Available',)])
    r=a.post(edit,data={**changed,'status':'Lost'})
    check('AD-14','Invalid resource status rejected (400)',r.status_code==400 and q('SELECT Status FROM Equipment WHERE EquipmentID=?',(eid,))==[('Available',)])
    target=ids['Student'][0][0]; rolepath=f'/admin/users/{target}/role'
    check('AD-15','Non-admin resource and role POST requests blocked',all(redirect_login(client(role).post(p,data=data)) for role in (None,'Student','Staff') for p,data in [(edit,changed),(delete,{}),('/admin/resources/add',good),(rolepath,{'role':'Admin'})]))
    r=a.post(delete)
    check('AD-16','Delete removes test resource',r.status_code==302 and not q('SELECT 1 FROM Equipment WHERE EquipmentID=?',(eid,)))
    r,ctx=get('/admin/transactions')
    check('AD-17','Transactions page lists joined borrowing records',r.status_code==200 and [x['RecordID'] for x in ctx.get('transactions',[])]==[x[0] for x in q('SELECT b.RecordID FROM BorrowingRecord b JOIN User u ON b.UserID=u.UserID JOIN Equipment e ON b.EquipmentID=e.EquipmentID ORDER BY b.RecordID DESC')])
    records=q('SELECT RecordID,BorrowStatus FROM BorrowingRecord ORDER BY RecordID')
    rid=records[0][0] if records else 1
    r=a.post(f'/admin/transactions/{rid}/status',data={'status':'Returned'})
    check('AD-18','Manual transaction status change blocked (403)',r.status_code==403 and q('SELECT RecordID,BorrowStatus FROM BorrowingRecord ORDER BY RecordID')==records)
    r,ctx=get('/admin/users')
    check('AD-19','Users page lists all users',r.status_code==200 and [x['UserID'] for x in ctx.get('users',[])]==[x[0] for x in q('SELECT UserID FROM User ORDER BY UserID')])
    r=a.post(rolepath,data={'role':'Staff'})
    check('AD-20','Admin can change Student role to Staff',r.status_code==302 and q('SELECT Role FROM User WHERE UserID=?',(target,))==[('Staff',)])
    r=a.post(rolepath,data={'role':'Invalid'})
    check('AD-21','Invalid role rejected',r.status_code==302 and q('SELECT Role FROM User WHERE UserID=?',(target,))==[('Staff',)])
    r=a.post(rolepath,data={'role':'Student'})
    check('AD-22','Admin can restore Student role',r.status_code==302 and q('SELECT Role FROM User WHERE UserID=?',(target,))==[('Student',)])
    with patch.object(uni,'read_rfid',return_value='ABC12345'):
        r=a.post('/resources/scan-rfid'); j=r.get_json() or {}
        check('AD-23','Admin RFID scan returns mocked UID',r.status_code==200 and j.get('success') and j.get('rfid')=='ABC12345')
        r=client('Student').post('/resources/scan-rfid')
        check('AD-24','Student RFID scan blocked',r.status_code==403)
    with patch.object(uni,'read_rfid',return_value=None):
        r=a.post('/resources/scan-rfid'); j=r.get_json() or {}
        check('AD-25','RFID timeout returns 408',r.status_code==408 and j.get('success') is False)
    borrowed=q("SELECT RecordID FROM BorrowingRecord WHERE BorrowStatus='Borrowed'")
    if borrowed:
        check('AD-26','Admin can open borrowed resource return page',a.get(f'/return/{borrowed[0][0]}').status_code==200)
    else:
        print('AD-26  SKIP  No borrowed record in database')

if __name__=='__main__':
    original=uni.DB_PATH
    old_config=dict(uni.app.config)
    with tempfile.TemporaryDirectory() as tmp:
        db=os.path.join(tmp,'test.db')
        try:
            if not os.path.isfile(original): raise FileNotFoundError(original)
            with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(db)) as dest:
                source.backup(dest)
            uni.DB_PATH=db
            uni.app.config.update(TESTING=True, PROPAGATE_EXCEPTIONS=False)
            run(db)
        finally:
            uni.DB_PATH=original
            uni.app.config.update(old_config)
    passed=sum(results); failed=len(results)-passed
    print(f'\n{passed} passed, {failed} failed, {len(results)} checks')
    sys.exit(1 if failed else 0)

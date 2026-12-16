import tempfile
import unittest
from unittest.mock import patch
from app import app, init, db


class PairTest(unittest.TestCase):
    def test_pair(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(app.config, DATABASE=tmp+'/test.db', TESTING=True):
            init()
            a, b = app.test_client(), app.test_client()

            def post(client, path='/', **data):
                with client.session_transaction() as s:
                    data['csrf'] = s['csrf']
                return client.post(path, data=data, follow_redirects=True).get_data(as_text=True)

            self.assertIn('Where’s home', a.get('/').text)
            with patch('app.search', return_value=[('Cardiff',51.48,-3.18)]):
                self.assertIn('Pick your spot', post(a, query='Cardiff'))
            self.assertIn('Create your account', post(a, choice=0))
            first = dict(name='Alex', login='Alex', password='sample-password')
            second = dict(name='Sam', login='sam', password='second-password')
            waiting = post(a, **first)
            self.assertIn('Copy link', waiting)
            self.assertNotIn('id="map"', waiting)
            with app.app_context():
                path = '/join/'+db().execute('SELECT invite FROM home').fetchone()[0]
            self.assertIn('Join Alex', b.get(path).text)
            self.assertIn('taken', post(b, path, **first))
            self.assertIn('without @', post(b, path, **dict(second, login='sam@example.org')))
            self.assertIn('id="map"', post(b, path, **second))
            self.assertEqual(app.test_client().get(path).status_code, 410)
            for client, partner in ((a,'Sam'),(b,'Alex')):
                page = client.get('/').text
                self.assertIn('const center = [51.48, -3.18]',page)
                self.assertIn('For '+partner,page)
            self.assertEqual(app.test_client().get('/tasks').status_code,403)
            post(a,'/tasks',title='Shopping',lat=51.48,lon=-3.18)
            task = b.get('/tasks').json[0]
            self.assertEqual(task['assignee'],'Sam')
            self.assertEqual(task['status'], 'open')
            self.assertTrue(task['incoming'])
            self.assertEqual(task['sender'], 'Alex')
            post(b,'/tasks/1',done='1')
            self.assertEqual(a.get('/tasks').json[0]['status'], 'reported')
            self.assertFalse(a.get('/tasks').json[0]['incoming'])
            post(a,'/tasks/1',done='1')
            self.assertEqual(b.get('/tasks').json[0]['status'], 'confirmed')
            post(b,'/tasks/1',done='0')
            self.assertEqual(a.get('/tasks').json[0]['status'], 'confirmed')
            post(a,'/tasks/1',done='0')
            self.assertEqual(b.get('/tasks').json[0]['status'], 'open')
            post(b,'/tasks',title='Tea',lat=51.48,lon=-3.18)
            self.assertEqual(a.get('/tasks').json[0]['assignee'],'Alex')
            self.assertEqual(len(a.get('/tasks').json),2)
            for client, details in ((a,first),(b,second)):
                self.assertIn('Welcome back', post(client,'/logout'))
                self.assertIn('Check your', post(client, login=details['login'],password='incorrect'))
                self.assertIn('id="map"', post(client, **details))
            self.assertEqual(a.post('/logout').status_code,400)
            other = app.test_client()
            other.get('/')
            post(other, **first)
            change = dict(name='Lex', login='lex', current=first['password'],
                          new_password='new-password', confirm='new-password')
            self.assertIn('without @', post(a,'/account',**dict(change,login='lex@example.org')))
            self.assertIn('incorrect', post(a,'/account',**dict(change,current='wrong')))
            self.assertIn('taken', post(a,'/account',**dict(change,login=second['login'])))
            self.assertIn('must match', post(a,'/account',**dict(change,confirm='typo')))
            self.assertIn('Changes saved', post(a,'/account',**change))
            self.assertEqual(other.get('/tasks').status_code,401)
            self.assertEqual(b.get('/tasks').status_code,200)
            self.assertIn('Lex', b.get('/').text)
            post(a,'/logout')
            self.assertIn('Check your', post(a,**first))
            self.assertIn('id="map"', post(a,login='lex',password='new-password'))

    def test_deadlines(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(app.config, DATABASE=tmp+'/test.db', TESTING=True):
            init()
            with app.app_context():
                db().executescript("""
                    INSERT INTO users(id,name,login,hash) VALUES(1,'Alex','alex',''),(2,'Sam','sam','');
                """)
            sender, recipient = app.test_client(), app.test_client()
            for uid, client in enumerate((sender, recipient), 1):
                with client.session_transaction() as session:
                    session.update(uid=uid, csrf='token')

            def update(client, number):
                return client.post('/tasks/'+str(number), data=dict(csrf='token', done='1'))

            with patch('app.current_time', return_value=1900000000):
                for timing in ('late', 'expire', 'expire', 'forever'):
                    result = sender.post('/tasks', data=dict(csrf='token', title=timing,
                        timing=timing, deadline=1900000060, lat=51, lon=-3))
                    self.assertEqual(result.status_code, 200)
                self.assertEqual(update(recipient, 3).status_code, 200)

            with patch('app.current_time', return_value=1900000120):
                for client in (sender, recipient):
                    tasks = {t['id']:t for t in client.get('/tasks').json}
                    self.assertEqual(tasks[1]['status'], 'open')
                    self.assertEqual(tasks[2]['status'], 'expired')
                    self.assertEqual(tasks[3]['status'], 'reported')
                    self.assertIsNone(tasks[4]['deadline'])
                    self.assertEqual({i for i,t in tasks.items() if t['penalty']}, {1,2})
                self.assertEqual(update(recipient, 2).status_code, 409)
                self.assertEqual(update(sender, 2).status_code, 409)
                update(recipient, 1)
                update(sender, 1)
                tasks = {t['id']:t for t in update(sender, 3).json}
                self.assertEqual(tasks[3]['status'], 'confirmed')
                self.assertFalse(tasks[3]['penalty'])
                self.assertEqual(tasks[1]['status'], 'confirmed')
                self.assertTrue(tasks[1]['penalty'])

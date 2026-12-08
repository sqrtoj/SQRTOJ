import re

import requests
from django.conf import settings
from django.core.cache import cache

from judge.models import Problem

_TIMEOUT = settings.OJ_REQUESTS_TIMEOUT


class APIError(Exception):
    pass


class OJAPI:
    @staticmethod
    def get_problem_data(url):
        """Return codename and judge name (for choosing API)."""
        presets = settings.OJ_PROBLEM_PRESET

        for preset in presets:
            regex = re.compile(preset['regex']).match(url)
            if regex is None:
                continue
            codename = preset['codename'] % regex.groups()
            return {
                'codename': codename,
                'judge': preset['judge'],
            }

        raise APIError('This link or online judge is not currently supported.')

    @staticmethod
    def _get_json(url):
        try:
            response = requests.get(url, timeout=_TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.Timeout:
            raise APIError('Connection timeout')
        except (requests.RequestException, ValueError) as e:
            raise APIError('External judge API error: %s' % e)

    @classmethod
    def _codeforces_problem_api(cls, codename, cache_key, contestlist_url, code_template):
        parts = codename.split('_')
        if len(parts) < 3:
            return None
        contestid = parts[1]
        try:
            contestid_int = int(contestid)
        except ValueError:
            return None

        contestset = cache.get(cache_key, None)
        max_contest_id = max((int(cid) for cid in contestset), default=-1) if contestset else -1

        if not contestset or contestid_int > max_contest_id:
            contestset_data = cls._get_json(contestlist_url)
            if not isinstance(contestset_data, dict) or contestset_data.get('status') != 'OK':
                return None

            contestset = [str(contest['id']) for contest in contestset_data.get('result', []) if 'id' in contest]
            cache.set(cache_key, contestset, settings.OJAPI_CACHE_TIMEOUT)

        if str(contestid_int) not in contestset:
            return None

        api_url = 'https://codeforces.com/api/contest.standings?contestId=%s'
        problemset_data = cls._get_json(api_url % contestid_int)

        if not isinstance(problemset_data, dict) or problemset_data.get('status') != 'OK':
            return None

        problemset = {}
        for problem in problemset_data.get('result', {}).get('problems', []):
            if 'contestId' not in problem or 'index' not in problem or 'name' not in problem:
                continue
            code = code_template % (problem['contestId'], problem['index'])
            problemset[code] = {
                'contestId': problem['contestId'],
                'index': problem['index'],
                'title': problem['name'],
            }

        return problemset.get(codename, None)

    @classmethod
    def CodeforcesProblemAPI(cls, codename):
        return cls._codeforces_problem_api(
            codename,
            cache_key='OJAPI_data_Codeforces',
            contestlist_url='https://codeforces.com/api/contest.list',
            code_template='CF_%s_%s',
        )

    @classmethod
    def AtcoderProblemAPI(cls, codename):
        problemset = cache.get('OJAPI_data_Atcoder', None)

        if problemset is None:
            api_url = 'https://kenkoooo.com/atcoder/resources/problems.json'
            problemset_data = cls._get_json(api_url)

            if not isinstance(problemset_data, list):
                return None

            code_template = 'AC_%s'  # I.e.: index = abc064_c

            problemset = {}

            for problem in problemset_data:
                if not isinstance(problem, dict) or 'id' not in problem:
                    continue
                code = code_template % (problem['id'])
                if code in problemset:
                    raise APIError('Problem code %s appeared twice in the problemset.' % code)
                problemset[code] = {
                    'contestId': problem.get('contest_id'),
                    'index': problem['id'],
                    'title': problem.get('title', ''),
                }

            cache.set('OJAPI_data_Atcoder', problemset, settings.OJAPI_CACHE_TIMEOUT)

        return problemset.get(codename, None)

    @staticmethod
    def VNOJProblemAPI(codename):
        try:
            if codename.startswith('VNOJ_'):
                codename = codename[len('VNOJ_'):]
            problem = Problem.objects.get(code=codename)
        except Problem.DoesNotExist:
            return None

        data = {
            'index': problem.code,
            'title': problem.name,
        }
        return data

    @staticmethod
    def KattisProblemAPI(codename):
        if codename.startswith('KATTIS_'):
            codename = codename[len('KATTIS_'):]
        try:
            verification = requests.get(
                url='https://open.kattis.com/problems/%s' % codename,
                timeout=_TIMEOUT,
            ).status_code
        except requests.Timeout:
            raise APIError('Connection timeout')
        except requests.RequestException as e:
            raise APIError('External judge API error: %s' % e)
        if verification != 200:
            return None

        title = 'Kattis - %s' % codename

        data = {
            'index': codename,
            'title': title,
        }
        return data

    @classmethod
    def CodeforcesGymProblemAPI(cls, codename):
        # NOTE: Storing contest list instead of problemset for cache optimization
        return cls._codeforces_problem_api(
            codename,
            cache_key='OJAPI_data_CodeforcesGym',
            contestlist_url='https://codeforces.com/api/contest.list?gym=true',
            code_template='CFGYM_%s_%s',
        )

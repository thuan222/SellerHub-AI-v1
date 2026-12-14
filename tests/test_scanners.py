import copy
from datetime import datetime, timezone
from decimal import Decimal
from email.message import Message
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request

from notebook_support import notebook_namespace


CELLS = [1, 3, 13, 14, 27, 28]
HARVESTER = 'mm2:harvester:normal'
ELDERWOOD = 'mm2:set:elderwood_set:normal'
ROBOTS = 'https://ggsel.net/robots.txt'


def detail_page(title='Harvester Ancient', rarity='Ancient'):
    lines = ['Other offers 3', 'Sellers: 3 · Offers: 3']
    for seller, price, delivery in [
        ('TheFlash247', '100.00', 'Manual'),
        ('Other Shop', '110.00', 'Manual'),
        ('Fast Shop', '90.00', 'Automatic'),
    ]:
        lines += [f'{seller}Image4.9(20)', f'{title} | Murder Mystery 2',
                  f'{delivery} delivery Normal {rarity}', f'{price} ₽', 'Buy']
    return '\n'.join(lines)


def year_detail_page(year='2021', split_attributes=False):
    """Reconstructed layout only: invented sellers/prices, no seller descriptions."""
    lines = ['Другие предложения 8', 'Продавцы: 8 · Предложения: 8']
    for number in range(8):
        seller = 'TheFlash247' if number == 0 else f'Fixture Seller {number}'
        delivery = 'Ручная выдача' if number % 2 == 0 else 'Автоматическая выдача'
        attributes = [delivery, 'Обычный', 'Древний', year]
        if split_attributes:
            attributes = delivery.split(' ', 1) + attributes[1:]
        lines += [f'{seller}Image4,9(20)', 'Harvester Ancient | Murder Mystery 2',
                  ('\n' if split_attributes else ' ').join(attributes), f'{100 + number},00 ₽', 'Купить']
    return '\n'.join(lines)


def inline_detail_html():
    """Inline boundaries can occur inside names, ratings, titles and prices."""
    blocks = ['<h2>Other offers <span>3</span></h2>',
              '<div>Sellers: <span>3</span> · Offers: <span>3</span></div>']
    for prefix, suffix, price, delivery in [
        ('TheFlash', '247', '100.00', 'Manual'),
        ('Fixture', 'Shop', '110.00', 'Manual'),
        ('Fast', 'Shop', '90.00', 'Automatic'),
    ]:
        integer, fraction = price.split('.')
        blocks.append(
            f'<article><div>{prefix}<span>{suffix}</span><span>4</span><span>.</span><b>9</b>(20)</div>'
            '<h3>Harv<span>ester</span> <strong>Ancient</strong> | Murder Mystery 2</h3>'
            f'<div><span>{delivery} delivery</span>\n <span>Normal</span> <span>Ancient</span>\n <span>2021</span></div>'
            f'<div><span>{integer[:1]}</span><span>{integer[1:]}</span><b>.</b><span>{fraction}</span><span> ₽</span></div>'
            '<button><span>Buy</span></button></article>')
    return ''.join(blocks)


class PublicResponse:
    def __init__(self, body, *, mime='text/plain', status=200, headers=None, length=True):
        self.body = BytesIO(body if isinstance(body, bytes) else body.encode('utf-8'))
        self.headers = Message()
        self.headers['Content-Type'] = mime + '; charset=utf-8'
        if length:
            self.headers['Content-Length'] = str(len(self.body.getvalue()))
        for key, value in (headers or {}).items():
            self.headers[key] = value
        self.status = status
        self.read_count = 0
        self.closed = False

    def read(self, size):
        self.read_count += 1
        return self.body.read(size)

    read1 = read

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True
        self.body.close()


class OpenerSequence:
    def __init__(self, responses):
        self.responses = list(responses)
        self.handlers = []
        self.requests = []

    def build(self, *handlers):
        self.handlers.append(handlers)

        def open_request(request, *, timeout):
            self.requests.append((request, timeout))
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

        return SimpleNamespace(open=open_request)


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.ns = self.enterContext(notebook_namespace(CELLS))

    def test_catalog_price_groups_identity_and_provenance_are_conservative(self):
        text = '\n'.join([
            'Sets', '1 234.50 ₽', 'Elderwood Set',
            'Sets', '1 2 3,00 ₽', 'Elderwood Set',
            'Sets', '-5,00 ₽', 'Elderwood Set',
            'Sets', '0 ₽', 'Elderwood Set',
            'Sets', '1000000000000 ₽', 'Elderwood Set',
            'Sets', '500,00 ₽', 'Unknown Set',
        ])
        rows = self.ns['parse_ggsel_catalog'](text, self.ns['CATALOG'], '', 'user_pasted_catalog_unverified')
        self.assertEqual(rows.displayed_price_rub.tolist(), ['1234.50', '500.00'])
        self.assertEqual(rows.candidate_id.tolist(), [ELDERWOOD, ''])
        self.assertFalse(rows.stock_verified.any())
        self.assertFalse(rows.composition_verified.any())
        self.assertTrue(rows.observed_at.eq('').all())
        self.assertTrue(rows.retrieved_at.eq('').all())
        ambiguous = {ELDERWOOD:'Elderwood Set', 'mm2:set:duplicate:normal':'Elderwood Set'}
        self.assertEqual(self.ns['parse_ggsel_catalog'](text, ambiguous, '', 'fixture').iloc[0].candidate_id, '')
        with self.assertRaises(ValueError):
            self.ns['parse_ggsel_catalog'](text, self.ns['CATALOG'], '', 'VERIFIED_LIVE')

    def test_detail_parser_rejects_wrong_item_rarity_variant_rating_and_ambiguous_prices(self):
        valid = detail_page()
        invalid = [
            valid.replace('Harvester Ancient | Murder Mystery 2', 'Elderwood Set Godly | Murder Mystery 2'),
            valid.replace('Normal Ancient', 'Normal Godly'),
            valid.replace('Normal Ancient', 'Chroma Ancient'),
            valid.replace('Manual delivery', 'Example delivery'),
            valid.replace('4.9(20)', '5.9(20)'),
            valid.replace('110.00 ₽', '1 10.00 ₽'),
            valid.replace('110.00 ₽', '-110.00 ₽'),
            valid.replace('110.00 ₽', '110.00 ₽\n120.00 ₽'),
            valid.replace('110.00 ₽', ''),
            valid.replace('Offers: 3', 'Offers: 4'),
            'x' * 400001,
        ]
        for text in invalid:
            with self.subTest(text=text[:80]), self.assertRaises(ValueError):
                self.ns['parse_detail_text'](HARVESTER, text)
        rows = self.ns['parse_detail_text'](HARVESTER, valid.replace('Normal Ancient', 'No Chroma Ancient'))
        self.assertEqual([row['seller'] for row in rows], ['TheFlash247', 'Other Shop', 'Fast Shop'])
        self.assertTrue(all(row['variant'] == 'normal' and not row['identity_verified'] for row in rows))
        names = self.ns['parse_detail_text'](HARVESTER, valid.replace('Other ShopImage', 'ShopImageImage'))
        self.assertEqual(names[1]['seller'], 'ShopImage')

    def test_minima_separate_delivery_history_and_own_shop(self):
        records = self.ns['parse_detail_text'](HARVESTER, detail_page())
        records.append(self.ns['detail_record'](HARVESTER, 'Historical Seller', '1', 'INDEXED_HISTORICAL_SNAPSHOT'))
        summary = self.ns['rank_detail_prices'](records, ['  theflash247  '])
        groups = {(row['data_scope'], row['delivery']):row for row in summary}
        self.assertEqual(len(groups), 3)
        manual = groups[('PASTED_PAGE_UNVERIFIED', 'manual')]
        self.assertEqual(manual['lowest_displayed_rub'], Decimal('100'))
        self.assertEqual(manual['lowest_other_shop_rub'], Decimal('110'))
        self.assertEqual(manual['other_shop_at_min'], 'Other Shop')
        self.assertEqual(groups[('PASTED_PAGE_UNVERIFIED', 'automatic')]['lowest_other_shop_rub'], Decimal('90'))
        self.assertTrue(all(row['lowest_other_shop_rub'] is None for row in self.ns['rank_detail_prices'](records, [])))
        with self.assertRaises(ValueError):
            self.ns['rank_detail_prices'](records, 'TheFlash247')

    def test_detail_year_metadata_supports_eight_mixed_delivery_offers_without_verification(self):
        for split in (False, True):
            with self.subTest(split_attributes=split):
                rows = self.ns['parse_detail_text'](HARVESTER, year_detail_page(split_attributes=split), scope='FIXTURE')
                self.assertEqual(len(rows), 8)
                self.assertEqual([row['delivery'] for row in rows].count('manual'), 4)
                self.assertEqual([row['delivery'] for row in rows].count('automatic'), 4)
                self.assertTrue(all(row['data_scope'] == 'FIXTURE' for row in rows))
                self.assertTrue(all(not row['observed_at'] and not row['retrieved_at'] for row in rows))
                self.assertTrue(all(not row['stock_verified'] and not row['identity_verified'] for row in rows))
                self.assertTrue(all(row['variant'] == 'normal' and row['rarity'] == 'ancient' for row in rows))
                summary = {row['delivery']:row for row in self.ns['rank_detail_prices'](rows, ['TheFlash247'])}
                self.assertEqual(summary['manual']['lowest_displayed_rub'], Decimal('100'))
                self.assertEqual(summary['manual']['lowest_other_shop_rub'], Decimal('102'))
                self.assertEqual(summary['automatic']['lowest_other_shop_rub'], Decimal('101'))
                self.assertEqual(summary['manual']['other_shop_count'], 3)
        historical = self.ns['parse_detail_text'](HARVESTER, year_detail_page(), scope='INDEXED_HISTORICAL_SNAPSHOT')
        self.assertTrue(all(row['data_scope'] == 'INDEXED_HISTORICAL_SNAPSHOT' and not row['observed_at'] for row in historical))

    def test_detail_year_is_bounded_and_does_not_relax_product_identity(self):
        current_year = datetime.now(timezone.utc).year
        for year in ('2000', str(current_year)):
            with self.subTest(year=year):
                self.assertEqual(len(self.ns['parse_detail_text'](HARVESTER, year_detail_page(year), scope='FIXTURE')), 8)
        invalid = [year_detail_page(year) for year in ('1999', str(current_year + 1), '9999', '202', '20210',
                                                      '-2021', '20x1', '2021 2022', '2021 extra')]
        valid = year_detail_page()
        invalid += [
            valid.replace('Обычный', 'Хрома'),
            valid.replace('Обычный', 'Chroma'),
            valid.replace('Древний', 'Божественный'),
            valid.replace('Древний 2021', '2021 Древний'),
            valid.replace('Harvester Ancient', 'Elderwood Set Godly'),
            valid.replace('Продавцы: 8', 'Продавцы: 7'),
            valid.replace('Предложения: 8', 'Предложения: 9'),
            valid.replace('Другие предложения 8', 'Другие предложения 9'),
            valid + '\nДругие предложения 1\nПродавцы: 1 · Предложения: 1',
        ]
        for text in invalid:
            with self.subTest(text=text[:100]), self.assertRaises(ValueError):
                self.ns['parse_detail_text'](HARVESTER, text, scope='FIXTURE')

    def test_duplicate_displayed_cards_and_inconsistent_ranked_attributes_are_rejected(self):
        valid = year_detail_page()
        first_card = '\n'.join(valid.splitlines()[2:7])
        nine = valid.replace('Другие предложения 8', 'Другие предложения 9').replace('Предложения: 8', 'Предложения: 9')
        with self.assertRaisesRegex(ValueError, 'Duplicate displayed offer'):
            self.ns['parse_detail_text'](HARVESTER, nine + '\n' + first_card, scope='FIXTURE')
        # Multiple distinguishable offers from one seller remain supported.
        for extra in (first_card.replace('100,00 ₽', '120,00 ₽'), first_card.replace('Ручная', 'Автоматическая')):
            rows = self.ns['parse_detail_text'](HARVESTER, nine + '\n' + extra, scope='FIXTURE')
            self.assertEqual(len(rows), 9)
            self.assertEqual(sum(group['offer_count'] for group in self.ns['rank_detail_prices'](rows, ['TheFlash247'])), 9)
        rows = self.ns['parse_detail_text'](HARVESTER, valid, scope='FIXTURE')
        with self.assertRaisesRegex(ValueError, 'Duplicate displayed offer'):
            self.ns['rank_detail_prices'](rows + [dict(rows[0])], ['TheFlash247'])
        for field, value in (('rarity', 'godly'), ('variant', 'chroma'), ('category', 'SET')):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.ns['rank_detail_prices']([{**rows[0], field:value}], ['TheFlash247'])
        with self.assertRaises(ValueError):
            self.ns['rank_detail_prices']([{'item_id':HARVESTER}], ['TheFlash247'])

    def test_html_inline_text_preserves_identity_ratings_prices_and_attribute_spacing(self):
        visible = self.ns['public_html_text'](inline_detail_html())
        self.assertIn('TheFlash2474.9(20)', visible)
        self.assertNotIn('TheFlash 247', visible)
        self.assertIn('Harvester Ancient | Murder Mystery 2', visible)
        self.assertIn('Manual delivery Normal Ancient 2021', visible)
        self.assertIn('110.00 ₽', visible)
        rows = self.ns['parse_detail_text'](HARVESTER, visible, scope='FIXTURE')
        self.assertEqual([row['seller'] for row in rows], ['TheFlash247', 'FixtureShop', 'FastShop'])
        self.assertEqual([row['price_rub'] for row in rows], [Decimal('100'), Decimal('110'), Decimal('90')])
        summary = {row['delivery']:row for row in self.ns['rank_detail_prices'](rows, ['TheFlash247'])}
        self.assertEqual(summary['manual']['other_shop_at_min'], 'FixtureShop')
        self.assertEqual(summary['manual']['lowest_other_shop_rub'], Decimal('110'))

    def test_detail_records_reject_invalid_prices_sources_and_product_retargeting(self):
        for price in [True, '-1', '0', 'NaN', 'Infinity', '1e3', '1000000000000']:
            with self.subTest(price=price), self.assertRaises(ValueError):
                self.ns['detail_record'](HARVESTER, 'Seller', price, 'FIXTURE')
        with self.assertRaises(ValueError):
            self.ns['parse_detail_text'](HARVESTER, detail_page(), scope='VERIFIED_LIVE')
        for changes in [
            {'url':'https://example.test/private'}, {'category':'SET'}, {'title':'Different Item'},
        ]:
            mappings = copy.deepcopy(self.ns['GGSEL_DETAIL_PAGES'])
            mappings[HARVESTER].update(changes)
            with patch.dict(self.ns, {'GGSEL_DETAIL_PAGES':mappings}), self.assertRaises(ValueError):
                self.ns['_detail_spec'](HARVESTER)

    def test_default_outputs_keep_all_historical_quotes_without_network(self):
        with patch('urllib.request.build_opener', side_effect=AssertionError('Default must not access the network')):
            with notebook_namespace(CELLS + [15, 30], overrides={'best_quotes':[]}) as ns:
                rows = ns['detail_rows']
                self.assertEqual(len(rows), 8)
                self.assertEqual(ns['GGSEL_OWN_SHOP_NAMES'], ['TheFlash247'])
                self.assertEqual({row['data_scope'] for row in rows}, {'INDEXED_HISTORICAL_SNAPSHOT'})
                self.assertEqual({row['delivery'] for row in rows}, {'unknown'})
                self.assertTrue(all(row['observed_at'] == '' and not row['stock_verified'] for row in rows))
                self.assertEqual(sorted(row['price_rub'] for row in rows if row['item_id'] == ELDERWOOD),
                                 [Decimal('238'), Decimal('239'), Decimal('269'), Decimal('299')])
                self.assertTrue(ns['catalog_preview'].empty)
                for name in ['ggsel_catalog_preview.csv', 'ggsel_seller_quotes.csv', 'ggsel_seller_minimums.csv',
                             'ggsel_seller_supplier_comparison.csv', 'ggsel_seller_scan_errors.csv']:
                    self.assertTrue((ns['OUT'] / name).is_file(), name)

    def test_supplier_join_retains_source_age_and_market_delivery(self):
        market = self.ns['rank_detail_prices'](self.ns['parse_detail_text'](HARVESTER, detail_page()), ['TheFlash247'])
        supplier = [{'candidate_id':HARVESTER, 'data_scope':'UNVERIFIED_INPUT', 'time_status':'STALE', 'min_quoted_usd':Decimal('5')}]
        joined = self.ns['compare_detail_supplier'](market, supplier)
        self.assertEqual({row['market_delivery'] for row in joined}, {'manual','automatic'})
        self.assertTrue(all(row['supplier_time_status'] == 'STALE' for row in joined))
        self.assertTrue(all(row['status'] == 'HISTORICAL_OR_UNVERIFIED_COMPARISON_ONLY' for row in joined))

    def test_authorization_flags_require_true_and_never_start_requests_implicitly(self):
        with patch('urllib.request.build_opener') as network:
            for authorized in [False, None, 1, 'true']:
                for name in ['fetch_ggsel_text', 'fetch_detail_pages']:
                    with self.subTest(name=name, authorized=authorized), self.assertRaises(PermissionError):
                        self.ns[name](authorized)
            network.assert_not_called()
        with notebook_namespace(CELLS + [30], overrides={'GGSEL_DETAIL_FETCH_AUTHORIZED':'false', 'best_quotes':[]}) as ns:
            self.assertEqual(ns['detail_rows'], [])
            self.assertIn('must be True or False', ns['detail_errors'][0]['reason'])

    def test_public_reader_uses_new_cookie_free_openers_and_never_follows_redirects(self):
        transport = OpenerSequence([
            PublicResponse('User-agent: *\nAllow: /', headers={'Set-Cookie':'fixture=secret'}),
            PublicResponse('<div>Sets</div><div>123.00 ₽</div><div>Elderwood Set</div>', mime='text/html'),
        ])
        with patch('urllib.request.build_opener', side_effect=transport.build), patch('time.sleep') as sleep, patch('time.monotonic', return_value=100.0):
            text = self.ns['fetch_ggsel_text'](True)
        self.assertIn('123.00 ₽', text)
        self.assertEqual(len(transport.handlers), 2)
        self.assertEqual(sleep.call_args.args, (3,))
        for handlers in transport.handlers:
            self.assertIsInstance(handlers[0], urllib.request.ProxyHandler)
            self.assertEqual(handlers[0].proxies, {})
            self.assertFalse(any(isinstance(handler, urllib.request.HTTPCookieProcessor) for handler in handlers))
            self.assertIsNone(handlers[1].redirect_request(None, None, 302, '', {}, 'https://example.test/redirect'))
        for request, timeout in transport.requests:
            self.assertEqual(request.get_method(), 'GET')
            self.assertEqual(timeout, 15)
            headers = {name.lower() for name, _ in request.header_items()}
            self.assertTrue(headers.isdisjoint({'authorization','proxy-authorization','cookie'}))
        redirect = OpenerSequence([urllib.error.HTTPError(ROBOTS, 302, 'Redirect', Message(), None)])
        with patch('urllib.request.build_opener', side_effect=redirect.build), patch('time.sleep'), self.assertRaises(self.ns['MarketFetchError']):
            self.ns['_public_text'](ROBOTS, mime='text/plain', max_bytes=100)
        self.assertEqual(len(redirect.requests), 1)

    def test_public_reader_bounds_declared_and_streaming_bodies_and_content_type(self):
        for response in [PublicResponse('123456'), PublicResponse('123456', length=False),
                         PublicResponse('123', mime='text/html'), PublicResponse('123', headers={'Content-Encoding':'gzip'})]:
            transport = OpenerSequence([response])
            with self.subTest(headers=str(response.headers)), patch('urllib.request.build_opener', side_effect=transport.build), patch('time.sleep'):
                with self.assertRaises(self.ns['MarketFetchError']):
                    self.ns['_public_text'](ROBOTS, mime='text/plain', max_bytes=5)
                self.assertTrue(response.closed)
        with patch('urllib.request.build_opener') as network, self.assertRaises(ValueError):
            self.ns['_public_text']('https://example.test/redirect', mime='text/plain', max_bytes=5)
        network.assert_not_called()

    def test_public_reader_stops_slow_body_and_backs_off_after_rate_limit(self):
        response = PublicResponse('body')
        transport = OpenerSequence([response])
        with patch('urllib.request.build_opener', side_effect=transport.build), patch('time.monotonic', side_effect=[100.0,100.0,126.0]):
            with self.assertRaisesRegex(self.ns['MarketFetchError'], 'time limit'):
                self.ns['_public_text'](ROBOTS, mime='text/plain', max_bytes=100)
        self.assertTrue(response.closed)
        limited = OpenerSequence([urllib.error.HTTPError(ROBOTS, 429, 'Limited', Message(), None)])
        with patch('urllib.request.build_opener', side_effect=limited.build), patch('time.sleep'), patch('time.monotonic', return_value=200.0):
            with self.assertRaisesRegex(self.ns['MarketFetchError'], 'HTTP 429'):
                self.ns['_public_text'](ROBOTS, mime='text/plain', max_bytes=100)
            with self.assertRaisesRegex(self.ns['MarketFetchError'], 'cooling down'):
                self.ns['_public_text'](ROBOTS, mime='text/plain', max_bytes=100)
        self.assertEqual(len(limited.requests), 1)

    def test_robots_policy_rejects_unsupported_rules_and_respects_rate_bounds(self):
        for text in ['<html>blocked</html>', 'Allow: /', 'User-agent: *\nDisallow: /*private',
                     'User-agent: *\nAllow: /public$', 'User-agent: *\nCrawl-delay: 0.5',
                     'User-agent: *\nRequest-rate: 0/10']:
            with self.subTest(text=text), self.assertRaises(self.ns['MarketFetchError']):
                self.ns['_public_policy'](text)
        policy = self.ns['_public_policy']('User-agent: *\nAllow: /\nCrawl-delay: 7\nRequest-rate: 1/12')
        self.assertEqual(self.ns['_public_interval'](policy, self.ns['GGSEL_URL']), 12)
        with self.assertRaises(self.ns['MarketFetchError']):
            self.ns['_public_interval'](self.ns['_public_policy']('User-agent: *\nCrawl-delay: 120\nAllow: /'), self.ns['GGSEL_URL'])
        read = Mock(return_value='User-agent: *\nDisallow: /')
        with patch.dict(self.ns, {'_public_text':read}), self.assertRaises(PermissionError):
            self.ns['fetch_ggsel_text'](True)
        self.assertEqual([call.args[0] for call in read.call_args_list], [ROBOTS])

    def test_detail_fetch_keeps_partial_data_unverified_and_stops_after_failure(self):
        def read(url, **kwargs):
            if url == ROBOTS:
                return 'User-agent: *\nAllow: /'
            if url == self.ns['DETAIL_ID_URLS'][HARVESTER]:
                return '\n'.join('<div>' + line + '</div>' for line in detail_page().splitlines())
            raise self.ns['MarketFetchError']('Public HTTP 403; stopped without retry.')
        fetch = Mock(side_effect=read)
        with patch.dict(self.ns, {'_public_text':fetch}):
            rows, failures = self.ns['fetch_detail_pages'](True)
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]['item_id'], ELDERWOOD)
        self.assertEqual(len(fetch.call_args_list), 3)
        self.assertTrue(all(row['data_scope'] == 'HTTP_FETCH_UNVERIFIED' and row['retrieved_at'] and not row['observed_at'] for row in rows))
        self.assertTrue(all(not row['stock_verified'] and not row['identity_verified'] for row in rows))

    def test_html_and_file_text_readers_bound_input_and_remove_executable_content(self):
        text = self.ns['public_html_text']('<head>Wrong title</head><div>Seller<span>Name</span></div><script>Secret script</script><p>100 &amp; 200 ₽</p>')
        self.assertEqual(text, 'SellerName\n100 & 200 ₽')
        path = Path(self.ns['OUT']) / 'input.txt'
        path.write_text('x' * 400001, encoding='utf-8')
        with self.assertRaises(ValueError):
            self.ns['read_market_text_file'](path)
        path.write_bytes(b'x' * 1600001)
        with self.assertRaises(ValueError):
            self.ns['read_market_text_file'](path)
        path.write_text('\ufeffOther offers', encoding='utf-8')
        self.assertEqual(self.ns['read_market_text_file'](path), 'Other offers')


if __name__ == '__main__':
    unittest.main()

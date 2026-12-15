"""Supplier and hypothetical-price regressions run from the actual notebook cells."""

import copy
import csv
from datetime import datetime, timezone, timedelta
from decimal import Decimal, localcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from notebook_support import notebook_namespace


class SupplierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = notebook_namespace([1, 3, 17, 18, 19, 22, 23, 24])
        cls.ns = cls.runtime.__enter__()
        cls.now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)

    @classmethod
    def tearDownClass(cls):
        cls.runtime.__exit__(None, None, None)

    def parse(self, messages, **kwargs):
        return self.ns['parse_discord_stock'](
            messages, self.ns['CATALOG'], self.ns['DISCORD_CHANNELS'], now=self.now, **kwargs)

    def rank(self, rows):
        return self.ns['rank_supplier_quotes'](rows, now=self.now)

    def message(self, price='5', **kwargs):
        return {'text': f'WTS MM2\n2x Harvester ${price}/1',
                'observed_at': self.now.isoformat(), **kwargs}

    def best(self):
        rows, _ = self.parse([self.message()])
        return self.rank(rows)[1][0]

    def whatif(self, quotes=None, cards=None, **kwargs):
        quotes = [self.best()] if quotes is None else quotes
        if cards is None:
            cards = [{'candidate_id': 'mm2:harvester:normal', 'displayed_price_rub': '1000',
                      'provenance': 'user_pasted_catalog_unverified', 'observed_at': self.now.isoformat()}]
        config = dict(fx='90', acq_rate='0', acq_fixed='0', fee='0.10',
                      fee_fixed='0', min_profit='20', tick='1')
        config.update(kwargs)
        return self.ns['whatif_catalog_comparison'](quotes, cards, now=self.now, **config)

    def test_all_67_historical_samples_are_preserved_and_unverified(self):
        messages = copy.deepcopy(self.ns['DISCORD_SAMPLE_MESSAGES'])
        before = copy.deepcopy(messages)
        counts, all_rows = [], []
        for message in messages:
            rows, _ = self.parse([message])
            counts.append(len(rows))
            all_rows.extend(rows)
        self.assertEqual(counts, [15, 19, 0, 33])
        self.assertEqual(messages, before)
        self.assertEqual(len(all_rows), 67)
        self.assertEqual(sum(row['unit_basis'] == 'EXPLICIT_PER_ONE' for row in all_rows), 34)
        self.assertEqual(sum(row['unit_basis'] == 'CONFIRMED_MESSAGE_CONVENTION' for row in all_rows), 33)
        self.assertTrue(all(row['source'] == 'USER_SAMPLE_NOT_LIVE' for row in all_rows))
        self.assertFalse(any(row['stock_verified'] or row['composition_verified'] for row in all_rows))
        ranked, best, channels, _ = self.rank(all_rows)
        self.assertEqual(len(ranked), 67)
        self.assertEqual(channels, [])
        self.assertTrue(all(row['data_scope'] == 'SAMPLE' for row in best))
        soul = next(row for row in best if row['item'] == 'Soul Set')
        self.assertEqual(soul['min_quoted_usd'], Decimal('15.5'))

    def test_reviewed_batch_has_ids_without_promoting_stock_or_bundle_claims(self):
        with notebook_namespace([1, 3, 8, 9, 17, 18, 20]) as ns:
            rows = ns['rows']
            self.assertEqual(len(rows), 57)
            self.assertTrue(all(row['candidate_id'] and row['unit_usd'] for row in rows))
            self.assertFalse(ns['questions']['type'].eq('ITEM_IDENTITY').any())
            self.assertFalse(any(row['stock_verified'] for row in rows))
            checked = {row['candidate_id'] for row in rows if row['composition_verified']}
            self.assertEqual(checked, {'mm2:set:xeno_set:normal', 'mm2:set:ocean_set:normal',
                                       'mm2:set:australis_set:normal'})
            self.assertEqual(sum(row['composition_verified'] for row in rows), 3)
            by_name = {row['item_text']: row for row in rows}
            expected = {
                'Sunrise': 'mm2:sunrise:normal',
                'Sunset': 'mm2:sunset:normal',
                'Icecream': 'mm2:icecream:normal',
                'Chroma Icecream': 'mm2:icecream:chroma',
                'Bloom Knife': 'mm2:bloom:normal',
                'Bloom Set': 'mm2:set:bloom_set:normal',
                'Traveler / Trav axe': 'mm2:travelers_axe:normal',
                'Traveler / trav gun': 'mm2:travelers_gun:normal',
                'Mortal Set': 'mm2:set:mortal_set:normal',
            }
            self.assertEqual({name: by_name[name]['candidate_id'] for name in expected}, expected)
            self.assertIsNone(by_name['Mortal Set']['stock_claimed'])
            self.assertFalse(by_name['Mortal Set']['composition_verified'])
            ambiguous, _ = self.parse([self.message(text='WTS\n5x Ice Cream $3/1')],
                                      aliases=ns['DISCORD_CONFIRMED_ALIASES'])
            self.assertIn('ITEM_IDENTITY', ambiguous[0]['review_flags'])

    def test_unit_confirmation_is_scoped_to_its_message(self):
        messages = [self.message(text='WTS\n82x Chroma Boneblade $0.7', unit_price_confirmed=True),
                    self.message(text='WTS\n82x Chroma Boneblade $0.7')]
        before = copy.deepcopy(messages)
        rows, _ = self.parse(messages)
        self.assertEqual([row['unit_usd'] for row in rows], ['0.7', ''])
        self.assertEqual(messages, before)
        self.assertEqual(len(self.rank(rows)[0]), 1)

    def test_signed_and_partial_numbers_never_become_ranked_positive_quotes(self):
        for entry in [
            '-2x Harvester $5/1', '+2x Harvester $5/1', '−2x Harvester $5/1',
            '1,002x Harvester $5/1', '3.5x Harvester $5/1', '2x Harvester -$5/1',
            '2x Harvester -5$/1', '2x Harvester $0.123/1', '2x Harvester $5/1.5',
            '2x Harvester $5/10', '2x Harvester $5 $10', '2x Harvester $0/1',
        ]:
            for text in ('WTS\n' + entry, 'Selling ' + entry):
                with self.subTest(text=text):
                    rows, _ = self.parse([{'text': text}])
                    self.assertEqual(self.rank(rows)[0], [])
        rows, _ = self.parse([{'text': 'Selling\n- 2x Harvester $5/1\n• 3x Corrupt 6 USD each'}])
        self.assertEqual([row['stock_claimed'] for row in rows], [2, 3])
        self.assertEqual([row['unit_usd'] for row in rows], ['5', '6'])

    def test_buy_mixed_unavailable_and_impossible_stock_are_not_ranked(self):
        rows, _ = self.parse([{'text': 'WTB\n2x Harvester $1/1\nWTS\n0x Harvester $2/1\n'
                                     '2x Harvester $3/1 sold out\n10000001x Harvester $4/1\n'
                                     '1x Harvester buying $5/1\n2x Harvester $6/1'}])
        self.assertEqual(self.rank(rows)[0], [])
        self.assertIn('REVIEW_STOCK', {row['status'] for row in rows})
        unknown, _ = self.parse([{'text': '2x Harvester $5/1'}])
        self.assertIn('SELL_SIDE', unknown[0]['review_flags'])
        self.assertEqual(self.rank(unknown)[0], [])

    def test_aliases_are_explicit_nonmutating_and_cannot_contradict_known_identity(self):
        aliases = {'Harv': 'mm2:harvester:normal'}
        rows, _ = self.parse([self.message(text='WTS\n2x Harv $5/1')], aliases=aliases)
        self.assertEqual(aliases, {'Harv': 'mm2:harvester:normal'})
        self.assertEqual(rows[0]['match_basis'], 'CONFIRMED_ALIAS')
        for invalid in [[], {'Harv': []}, {'Harvester': 'mm2:icepiercer:normal'},
                        {'Chroma Harvester': 'mm2:harvester:normal'},
                        {'Harv': 'mm2:harvester:normal', 'harv': 'mm2:icepiercer:normal'}]:
            with self.subTest(aliases=invalid), self.assertRaises(ValueError):
                self.parse([self.message()], aliases=invalid)
        without, _ = self.parse([self.message(text='WTS\n2x Harv $5/1')])
        self.assertEqual(without[0]['match_basis'], 'ALIAS_HINT_ONLY')
        self.assertTrue(self.rank(without)[1][0]['group_key'].startswith('label:'))

    def test_optional_matcher_failure_or_hint_never_verifies_identity(self):
        def unavailable(*args, **kwargs):
            raise RuntimeError('matcher unavailable')
        rows, _ = self.parse([self.message(text='WTS\n2x Unknown Blade $5/1')], candidate_fn=unavailable)
        self.assertIn('MATCHER_UNAVAILABLE', rows[0]['review_flags'])
        self.assertEqual(rows[0]['candidate_id'], '')
        matcher = lambda *args, **kwargs: [{'rank_score': 99, 'candidate_id': 'mm2:harvester:normal', 'candidate': 'Wrong label'}]
        rows, _ = self.parse([self.message(text='WTS\n2x Unknown Blade $5/1')], candidate_fn=matcher)
        self.assertEqual(rows[0]['candidate_name'], 'Harvester')
        self.assertEqual(rows[0]['match_basis'], 'AI_HINT_ONLY')
        self.assertEqual(self.rank(rows)[1][0]['candidate_id'], '')

    def test_fresh_stale_unknown_invalid_future_and_sample_minima_stay_separate(self):
        messages = [self.message('50'),
                    self.message('1', observed_at=(self.now - timedelta(days=3)).isoformat()),
                    self.message('0.50', observed_at=''),
                    self.message('0.40', observed_at='not-a-date'),
                    self.message('0.30', observed_at=(self.now + timedelta(hours=1)).isoformat()),
                    self.message('0.20', sample=True)]
        rows, _ = self.parse(messages)
        rows[1]['time_status'] = 'RECENT_UNVERIFIED'  # Recompute; never trust a stored label.
        ranked, best, _, _ = self.rank(rows)
        self.assertEqual(len(ranked), 6)
        self.assertEqual(len(best), 6)
        minima = {(row['data_scope'], row['time_status']): row['min_quoted_usd'] for row in best}
        self.assertEqual(minima[('UNVERIFIED_INPUT', 'RECENT_UNVERIFIED')], Decimal('50'))
        self.assertEqual(minima[('UNVERIFIED_INPUT', 'STALE')], Decimal('1'))
        self.assertEqual(minima[('SAMPLE', 'RECENT_UNVERIFIED')], Decimal('0.20'))
        self.assertTrue(all(row['status'] == 'UNVERIFIED_QUOTE_MINIMUM' for row in best))

    def test_timezone_is_required_and_age_boundary_is_explicit(self):
        classify = self.ns['d_time_info']
        self.assertEqual(classify((self.now - timedelta(hours=24)).isoformat(), now=self.now)[0], 'RECENT_UNVERIFIED')
        self.assertEqual(classify((self.now - timedelta(hours=24, seconds=1)).isoformat(), now=self.now)[0], 'STALE')
        self.assertEqual(classify('2026-12-15T12:00:00', now=self.now)[0], 'INVALID_TIME')
        self.assertEqual(classify('', now=self.now)[0], 'UNKNOWN_TIME')
        with self.assertRaises(ValueError):
            self.parse([self.message()], max_age_hours=0)

    def test_channel_comparison_requires_a_real_allowed_message_link(self):
        guild, channel = next(iter(self.ns['DISCORD_CHANNELS']))
        link = f'https://discord.com/channels/{guild}/{channel}/12345'
        rows, _ = self.parse([self.message(url=link), self.message('1', sample=True, url=link)])
        self.assertEqual(len(self.rank(rows)[2]), 1)
        self.assertEqual(self.rank(rows)[2][0]['min_quoted_usd'], Decimal('5'))
        for url in ['https://discord.com/channels/1/2/3', link + '?token=secret', link.replace('https:', 'http:')]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.parse([self.message(url=url)])
        rows[0]['url'] = 'https://discord.com/channels/1/2/3'
        self.assertEqual(self.rank(rows)[2], [])

    def test_own_supplier_is_excluded_from_rank_minimum_and_channel_without_mutation(self):
        guild, channel = next(iter(self.ns['DISCORD_CHANNELS']))
        link = f'https://discord.com/channels/{guild}/{channel}/12345'
        for seller in ['TheFlash247', '  tHeFlAsH247  ', 'ＴｈｅＦｌａｓｈ２４７']:
            with self.subTest(seller=seller):
                rows, _ = self.parse([
                    self.message('1', seller=seller, url=link),
                    self.message('2', seller='TheFlash247_store', url=link),
                    self.message('3', seller='Supplier A', url=link),
                ])
                before = copy.deepcopy(rows)
                ranked, best, channels, _ = self.rank(rows)
                self.assertEqual({row['seller'] for row in ranked}, {'TheFlash247_store', 'Supplier A'})
                self.assertEqual(len(best), 1)
                self.assertEqual(best[0]['seller'], 'TheFlash247_store')
                self.assertEqual(best[0]['min_quoted_usd'], Decimal('2'))
                self.assertEqual(best[0]['quote_count'], 2)
                self.assertEqual(len(channels), 1)
                self.assertEqual(channels[0]['seller'], 'TheFlash247_store')
                self.assertEqual(channels[0]['min_quoted_usd'], Decimal('2'))
                self.assertEqual(channels[0]['quote_count'], 2)
                self.assertEqual(rows, before)
        own_rows, _ = self.parse([self.message('1', seller='TheFlash247')])
        self.assertEqual(self.rank(own_rows), ([], [], [], []))

    def test_own_supplier_matching_collapses_whitespace_but_does_not_remove_it(self):
        with patch.dict(self.ns, {'OWN_SELLER': '  The   Flash 247  '}):
            rows, _ = self.parse([
                self.message('1', seller='ＴＨＥ\u3000ＦＬＡＳＨ\u3000２４７'),
                self.message('1.5', seller='the\t flash  247'),
                self.message('2', seller='TheFlash247'),
                self.message('3', seller='The Flash 247 Plus'),
            ])
            ranked, best, _, _ = self.rank(rows)
        self.assertEqual({row['seller'] for row in ranked}, {'TheFlash247', 'The Flash 247 Plus'})
        self.assertEqual(best[0]['seller'], 'TheFlash247')
        self.assertEqual(best[0]['min_quoted_usd'], Decimal('2'))

    def test_variants_full_sets_and_stock_claims_remain_distinct(self):
        rows, _ = self.parse([self.message(text='WTS\n2x Bringer Set $5/1\n1x Chroma Bringer Set $10/1\n'
                                                   '3x Full Elderwood Set $12/1\n4x Elderwood Set $2/1')])
        best = self.rank(rows)[1]
        self.assertEqual(len(best), 4)
        duplicate = [rows[-1], copy.deepcopy(rows[-1])]
        minimum = self.rank(duplicate)[1][0]
        self.assertEqual(minimum['stock_claimed_at_min'], 4)
        self.assertEqual(minimum['quote_count'], 2)
        self.assertEqual(sum(row['composition_verified'] for row in rows), 0)

    def test_input_validation_has_clear_errors_instead_of_type_crashes(self):
        for invalid in ['text', {}, [None], [{'text': 123}], [self.message(sample='true')],
                        [self.message(seller=42)], [self.message(unit_price_confirmed=1)]]:
            with self.subTest(messages=invalid), self.assertRaises(ValueError):
                self.parse(invalid)
        for rate in [True, 'NaN', 'Infinity', '0', '-1', '1e100000', '0.000000001']:
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                self.parse([self.message()], rate=rate)

    def test_unpaired_surrogates_are_rejected_by_field_without_echoing_input(self):
        for field in ('text', 'url', 'seller', 'observed_at'):
            for surrogate in ('\ud800', '\udfff'):
                with self.subTest(field=field, surrogate=ord(surrogate)):
                    invalid = self.message(**{field: 'private-input-' + surrogate})
                    with self.assertRaises(ValueError) as caught:
                        self.parse([self.message(), invalid])
                    self.assertEqual(str(caught.exception),
                                     f'Message 2 {field} must contain valid Unicode text.')
                    self.assertNotIn('private-input', str(caught.exception))

    def test_json_surrogate_input_produces_scoped_error_and_empty_exports(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'messages.json'
            for field in ('text', 'url', 'seller', 'observed_at'):
                with self.subTest(field=field):
                    path.write_text(json.dumps([self.message(**{field: 'private-input-\ud800'})]),
                                    encoding='utf-8')
                    overrides = {'DISCORD_MESSAGES_JSON': str(path),
                                 'DISCORD_USE_USER_SAMPLES': True,
                                 'suggest_items': lambda *args, **kwargs: []}
                    with notebook_namespace([1, 3, 17, 18, 20], overrides=overrides) as ns:
                        self.assertEqual(ns['rows'], [])
                        self.assertFalse(ns['using_samples'])
                        self.assertEqual(ns['DISCORD_INPUT_ISSUES'], [{
                            'input': 'discord', 'code': 'DISCORD_INPUT_ERROR',
                            'message': f'Message 1 {field} must contain valid Unicode text.',
                        }])
                        with (ns['OUT'] / 'discord_supplier_preview.csv').open(
                                encoding='utf-8', newline='') as stream:
                            self.assertEqual(list(csv.DictReader(stream)), [])

    def test_valid_unicode_and_json_emoji_surrogate_pair_round_trip_to_csv(self):
        message = self.message(text='WTS MM2\n2x Kiếm đẹp 🗡️ $5/1', seller='Người bán 😀')
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'messages.json'
            # JSON encodes emoji as a valid surrogate pair; its decoder restores a scalar.
            path.write_text(json.dumps([message]), encoding='utf-8')
            overrides = {'DISCORD_MESSAGES_JSON': str(path),
                         'suggest_items': lambda *args, **kwargs: []}
            with notebook_namespace([1, 3, 17, 18, 20], overrides=overrides) as ns:
                self.assertEqual(ns['DISCORD_INPUT_ISSUES'], [])
                self.assertEqual(len(ns['rows']), 1)
                self.assertEqual(ns['rows'][0]['item_text'], 'Kiếm đẹp 🗡️')
                self.assertEqual(ns['rows'][0]['seller'], 'Người bán 😀')
                with (ns['OUT'] / 'discord_supplier_preview.csv').open(
                        encoding='utf-8', newline='') as stream:
                    exported = list(csv.DictReader(stream))
                self.assertEqual(exported[0]['item_text'], 'Kiếm đẹp 🗡️')
                self.assertEqual(exported[0]['seller'], 'Người bán 😀')

    def test_whatif_uses_decimal_fees_and_rounds_floor_up_to_the_tick(self):
        quote = {**self.best(), 'min_quoted_usd': '10'}
        result = self.whatif([quote], acq_rate='0.02', acq_fixed='3', fee_fixed='1', tick='0.5')[0]
        self.assertEqual(result['assumed_restock_cost_rub'], Decimal('921'))
        self.assertEqual(result['illustrative_target_rub'], Decimal('999.5'))
        self.assertEqual(result['illustrative_safe_floor_rub'], Decimal('1047'))
        self.assertEqual(result['estimated_profit_rub'], Decimal('-22.45'))
        self.assertEqual(result['status'], 'WHAT_IF_BELOW_FLOOR')
        self.assertIs(result['write_enabled'], False)
        self.assertEqual(result['comparison_scope'], 'HISTORICAL_OR_UNVERIFIED_ONLY')

    def test_whatif_does_not_inherit_low_global_decimal_precision(self):
        quote = {**self.best(), 'min_quoted_usd': '1'}
        cards = [{'candidate_id': quote['candidate_id'], 'displayed_price_rub': '10'}]
        with localcontext() as context:
            context.prec = 3
            result = self.whatif([quote], cards, fx='2', fee_fixed='0.03', min_profit='0.05', tick='0.25')[0]
        self.assertEqual(result['illustrative_target_rub'], Decimal('9.75'))
        self.assertEqual(result['illustrative_safe_floor_rub'], Decimal('2.50'))
        self.assertEqual(result['estimated_profit_rub'], Decimal('6.745'))
        self.assertEqual(result['estimated_roi_pct'], Decimal('337.25'))

    def test_invalid_partial_config_is_rejected_and_missing_config_is_explicit(self):
        result = self.whatif(fx=None)[0]
        self.assertEqual(result['status'], 'MISSING_VERIFIED_PRICING_CONFIG')
        self.assertIsNone(result['estimated_profit_rub'])
        for config in [{'fx': None, 'fee': '1'}, {'acq_rate': True}, {'tick': None}, {'min_profit': '-1'},
                       {'fx': '1e100000'}, {'fee': 'NaN'}, {'tick': '0.000000001'}]:
            with self.subTest(config=config), self.assertRaises(ValueError):
                self.whatif(**config)
        result = self.whatif(cards=[{'candidate_id': 'mm2:harvester:normal', 'displayed_price_rub': '0.5'}])[0]
        self.assertIsNone(result['illustrative_target_rub'])
        self.assertIsNone(result['estimated_profit_rub'])
        self.assertEqual(result['status'], 'WHAT_IF_BELOW_FLOOR')

    def test_whatif_excludes_own_shop_and_preserves_market_provenance_and_age(self):
        cards = [
            {'candidate_id': 'mm2:harvester:normal', 'displayed_price_rub': '1', 'seller': 'TheFlash247', 'provenance': 'copy'},
            {'candidate_id': 'mm2:harvester:normal', 'displayed_price_rub': '1000', 'seller': 'Other', 'provenance': 'copy', 'observed_at': self.now.isoformat()},
            {'candidate_id': 'mm2:harvester:normal', 'displayed_price_rub': '10', 'provenance': 'copy', 'observed_at': (self.now - timedelta(days=5)).isoformat()},
            {'candidate_id': 'mm2:harvester:normal', 'displayed_price_rub': '20', 'provenance': 'historical_snapshot'},
        ]
        quote = {**self.best(), 'data_scope': 'SAMPLE'}
        result = self.whatif([quote], cards, own_names=['theflash247'])
        self.assertEqual(len(result), 3)
        prices = {(row['market_data_scope'], row['market_time_status']): row['ggsel_min_displayed_rub'] for row in result}
        self.assertEqual(prices[('copy', 'RECENT_UNVERIFIED')], Decimal('1000'))
        self.assertEqual(prices[('copy', 'STALE')], Decimal('10'))
        self.assertEqual(prices[('historical_snapshot', 'UNKNOWN_TIME')], Decimal('20'))
        self.assertTrue(all(row['data_scope'] == 'SAMPLE' and row['write_enabled'] is False for row in result))

    def test_whatif_rechecks_direct_supplier_minima_for_own_shop_without_mutation(self):
        base = self.best()
        for seller in ['TheFlash247', '  THEFLASH247  ', 'ＴｈｅＦｌａｓｈ２４７']:
            with self.subTest(seller=seller):
                quotes = [{**base, 'seller': seller, 'min_quoted_usd': '1'},
                          {**base, 'seller': 'TheFlash247_store', 'min_quoted_usd': '5'}]
                before = copy.deepcopy(quotes)
                result = self.whatif(quotes)
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0]['discord_min_quoted_usd'], Decimal('5'))
                # An explicit alias list must not discard the configured shop identity.
                alias_result = self.whatif(quotes, own_names=['Another owned shop'])
                self.assertEqual([row['discord_min_quoted_usd'] for row in alias_result], [Decimal('5')])
                self.assertEqual(quotes, before)

    def test_whatif_ignores_nonpositive_and_unknown_identity_quotes(self):
        for amount in ['NaN', '-1', '0', True, 'Infinity']:
            with self.subTest(amount=amount):
                self.assertEqual(self.whatif([{**self.best(), 'min_quoted_usd': amount}]), [])
                self.assertEqual(self.whatif(cards=[{'candidate_id': 'mm2:harvester:normal', 'displayed_price_rub': amount}]), [])
        self.assertEqual(self.whatif([{**self.best(), 'candidate_id': 'unknown'}]), [])

    def test_explicit_empty_input_file_never_falls_back_to_samples(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/'messages.json'
            path.write_text('[]', encoding='utf-8')
            overrides = {'DISCORD_MESSAGES_JSON': str(path), 'suggest_items': lambda *args, **kwargs: []}
            with notebook_namespace([1, 3, 17, 18, 20], overrides=overrides) as ns:
                self.assertFalse(ns['using_samples'])
                self.assertEqual(ns['rows'], [])
                self.assertTrue((ns['OUT']/'discord_supplier_preview.csv').read_text(encoding='utf-8').startswith('source,'))
            self.assertEqual(path.read_text(encoding='utf-8'), '[]')

    def test_supplier_exports_escape_spreadsheet_formulas_without_mutating_input(self):
        messages = [self.message(seller='=1+1')]
        overrides = {'DISCORD_MESSAGES': messages, 'suggest_items': lambda *args, **kwargs: []}
        with notebook_namespace([1, 3, 17, 18, 20], overrides=overrides) as ns:
            with (ns['OUT']/'discord_supplier_preview.csv').open(encoding='utf-8', newline='') as stream:
                exported = list(csv.DictReader(stream))
            self.assertEqual(exported[0]['seller'], "'=1+1")
            self.assertEqual(exported[0]['unit_usd'], '5')
            self.assertEqual(ns['rows'][0]['seller'], '=1+1')
        self.assertEqual(messages[0]['seller'], '=1+1')

    def test_raw_supplier_export_retains_own_quote_for_review_after_ranking(self):
        messages = [self.message('1', seller='TheFlash247'), self.message('5', seller='Supplier A')]
        before = copy.deepcopy(messages)
        overrides = {'DISCORD_MESSAGES': messages, 'suggest_items': lambda *args, **kwargs: []}
        with notebook_namespace([1, 3, 17, 18, 20, 22, 23], overrides=overrides) as ns:
            raw_rows = copy.deepcopy(ns['rows'])
            ranked, best, _, _ = ns['rank_supplier_quotes'](ns['rows'], now=self.now)
            with (ns['OUT']/'discord_supplier_preview.csv').open(encoding='utf-8', newline='') as stream:
                exported = list(csv.DictReader(stream))
            self.assertEqual([row['seller'] for row in exported], ['TheFlash247', 'Supplier A'])
            self.assertEqual([row['unit_usd'] for row in exported], ['1', '5'])
            self.assertEqual([row['seller'] for row in ranked], ['Supplier A'])
            self.assertEqual(best[0]['seller'], 'Supplier A')
            self.assertEqual(ns['rows'], raw_rows)
        self.assertEqual(messages, before)


if __name__ == '__main__':
    unittest.main()

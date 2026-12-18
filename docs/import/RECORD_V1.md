# Outside product records, version 1

This page is for people who write product records for us. It says what a record of version 1 is, how a file of records is read, when a line is refused and how a record is judged. It describes what the parser and the judge do today. How a file is delivered and what is stored are described elsewhere when they exist. An accepted record is no promise that it is stored or shown. These rules can change; a line names the version it follows in its field `version`.

The file record_v1.schema.json beside this page states the same record as a JSON Schema. Every host and every name on this page is made up.

## What a record is

A record is one JSON object on one line: one size or shade of one product, seen once in one shop.

It holds `version` (always 1) and nine sections, each a JSON object: collector, source, collection, permission, product, identifiers, variant, attributes and offer. All nine sections must be present. Inside a section, a field that is not required may be left out or written as null; both mean the same.

## The file

A file of records is UTF-8 without a byte order mark, with one record a line.

A line is at most 65,536 bytes, and at most 65,537 with its line end (LF or CRLF). A longer line is refused and the reading goes on with the next line.

A file holds at most 3,000,000 lines and at most 512 MiB of plain bytes, unless a higher bound is set for the reading (at most 4 GiB). A file past either bound is refused whole.

A file whose name ends in .gz is read through gzip, and its bounds count the plain bytes; a blank line is skipped and counted.

A key written twice in one object makes the line unreadable (line_not_json). NaN and Infinity are not numbers here: a line that holds one is line_not_json too.

Three more cases: a byte order mark at the start of the file costs the first line (line_not_json); a whole number of more than 4,300 digits refuses the line (line_not_json); a line made only of white space other than space, tab, carriage return and line feed is not a blank line (line_not_json).

## The fields

| section | field | type | required | rule |
| --- | --- | --- | --- | --- |
| (top) | version | integer | yes | the number 1 |
| collector | name | text | no | the collector's own short name: ASCII letters, digits, underscore, point and hyphen; at most 64 characters |
| collector | run_id | text | no | the collector's run: ASCII letters, digits, underscore, point, colon and hyphen; at most 64 characters |
| collector | tool | text | no | the collector's tool; at most 128 characters |
| collector | score | number | no | the collector's own score (see the formats); kept with the record, never read by the judge |
| source | host | host | yes | the shop's host (see the formats) |
| source | url | url | yes | the address of the listing; on source.host or a subdomain of it |
| source | market | text | no | the shop's market: two or three capital letters |
| source | listing_id | text | no | the shop's own id of the listing; at most 128 characters |
| source | variant_id | text | no | the shop's own id of the size or shade; at most 128 characters |
| collection | method | word | no | how the record was read |
| collection | client_name | text | no | the client string the tool sent; at most 256 characters |
| collection | identity | word | no | what the tool is, by the three identity words below |
| collection | robots | word | no | what the collector found in the shop's robots file |
| collection | first_status | integer | no | the first answer of the shop's server: an integer from 100 to 599, or the word check_page when a check page came first |
| collection | refusals_before | integer | no | how many refusals the collector met at this host before this record: an integer from 0 to 100000 |
| collection | observed_at | time | yes | when the listing was seen |
| collection | evidence | object | no | the saved page or feed the record was read from (see below) |
| permission | terms | word | no | what the collector found in the shop's terms |
| permission | terms_url | url | no | the address of those terms |
| permission | terms_read_at | time | no | when those terms were read |
| product | category_text | text | no | the shop's category words; at most 256 characters |
| product | title_text | text | yes | the title as the shop shows it; at most 512 characters |
| product | brand_text | text | no | the brand as the shop shows it; at most 128 characters |
| product | manufacturer_text | text | no | at most 128 characters |
| identifiers | gtin | text | no | 8, 12, 13 or 14 digits |
| identifiers | mpn | text | no | at most 64 characters |
| identifiers | sku | text | no | at most 128 characters |
| variant | size_value | decimal | no | the size, a number written as text |
| variant | size_unit | word | no | the unit of size_value |
| variant | pack_kind | word | no | the kind of pack |
| variant | shade_text | text | no | at most 128 characters |
| variant | option_text | text | no | the option as the shop shows it; at most 256 characters |
| offer | amount | decimal | yes | the price shown, a number written as text |
| offer | list_amount | decimal | no | the price before a sale; when given it must be above amount, else the record is held |
| offer | currency | text | yes | three capital letters |
| offer | price_kind | word | no | what kind of price amount is |
| offer | price_seen_in | word | no | where the price was seen |
| offer | stock | word | no | the stock as the shop states it |
| offer | stock_seen_in | word | no | where the stock was seen |

The section attributes has no row in this table; its own part below says what it may hold.

The evidence object has exactly two keys, both required: `file` (a text of at most 256 characters, the name of the saved page or feed) and `sha256` (64 lower-case hex characters, the digest of that file). The file named by `evidence` must be kept by the sender and shown to us on request.

Every text is measured as it was sent (padding counts) and must not be blank. A text must not hold a NUL character, and a lone surrogate escape refuses the line (line_field_type).

## The word lists

| list | words |
| --- | --- |
| method | `open_page`, `platform_feed`, `sitemap_page`, `partner_export`, `search_extract` |
| identity | `named`, `plain_browser`, `disguised` |
| robots | `allow`, `disallow`, `absent`, `not_read` |
| terms | `allowed`, `silent`, `forbidden`, `partner_yes`, `not_read` |
| size_unit | `ml`, `g`, `oz`, `pcs` |
| pack_kind | `retail`, `tester`, `gift_set`, `refill`, `sample`, `decant`, `bulk`, `unknown` |
| price_kind | `shelf`, `sale`, `member`, `from`, `wholesale`, `unknown` |
| seen_in | `structured`, `visible`, `both`, `feed` |
| stock | `in_stock`, `out_of_stock`, `preorder`, `unknown` |

The list seen_in holds the words of both price_seen_in and stock_seen_in. A word outside its list refuses the line (line_field_type).

The three identity words:

named: the client string names the tool.

plain_browser: a real browser engine that sends its own unaltered client string, with nothing added to look like a person.

disguised: anything changed or added to hide what the tool is (a borrowed or rotated client string, stealth patches, a proxy or a change of address to pass a limit, a solved or bypassed check, a person's cookies). A script that sends a browser's client string is disguised.

A record whose identity is plain_browser with a method other than open_page is refused as disguised: feeds, sitemaps and exports are read with a named client.

## The formats

| format | rule | longest |
| --- | --- | --- |
| decimal | digits, at most 11 before the point and, when there is a point, 1 to 6 after it; no sign, no exponent; a JSON string, never a JSON number | 18 |
| time | UTC, written YYYY-MM-DDTHH:MM:SS with an optional point and 1 to 6 digits after the seconds, then a final Z; it must be a real date and time | 27 |
| currency | three capital letters | 3 |
| market | two or three capital letters | 3 |
| host | lower-case labels of letters, digits and inner hyphens, joined by dots; at least two labels; no final dot | 253 |
| url | http or https (the scheme in any case), no space and no ASCII control character, at most 2,048 characters; it names a host, and a port, when given, is from 1 to 65535; source.url must be on source.host or a subdomain of it. An address is refused for a backslash anywhere, for a user name or password before the host and for an empty user part (an at sign directly after the two slashes); an at sign in the path or the query is allowed. An address that cannot be split into its parts is refused too: a full-width sign that stands for a slash, a question mark, a number sign, an at sign or a colon in the host part, or an IPv6 bracket left open | 2,048 |
| gtin | 8, 12, 13 or 14 digits | 14 |
| sha256 | 64 lower-case hex characters | 64 |
| score | a finite JSON number (not true or false) within a million either way, with at most 28 digits counted from the first non-zero digit, trailing zeros included; a score whose plain decimal text would pass 64 characters refuses the line, and the minus sign counts in the 64 characters; a zero always passes and is kept as 0 | 64 |
| first_status | an integer from 100 to 599, or the word check_page | - |
| refusals_before | an integer from 0 to 100000 | - |

## The attributes

The section attributes is {} or ONE object named by a category. The named categories and their fields:

- perfume: `concentration_text` (text up to 64), `gender_text` (text up to 64), `inspired` (true or false)
- makeup: `shade_code` (text up to 64), `finish_text` (text up to 64), `form_text` (text up to 64)
- skincare: `skin_type_text` (text up to 64), `form_text` (text up to 64), `spf` (a decimal)

A field of a named category may be left out or written as null. An unknown key inside a named category refuses the line (line_unknown_key).

Another category's name is lower-case letters and underscores, starting with a letter, at most 32 characters. Its object may carry at most 32 keys; each key is a lower-case letter followed by lower-case letters, digits or underscores, at most 64 characters; each value is null, true, false or a text of at most 256 characters.

Records of every category are read, but today only perfume records can be accepted; records of other categories are read and held.

A record of a category other than perfume must name its category in attributes (an empty object under the category's name is enough): without it, the record is read as perfume when its words say so, and as unknown otherwise.

## When a line is refused

A line that cannot be read as a record is refused with one of these words. The tests run in this order, and the first test that fails names the line:

- `line_too_long`: the line is longer than 65,536 bytes without its line end, or longer than 65,537 bytes with it (so a line ending in CRLF holds at most 65,535 bytes before it).
- `line_not_utf8`: the line is not valid UTF-8.
- `line_not_json`: the line is not one JSON value: it is cut off or broken, writes a key twice in one object, holds NaN or Infinity, or nests too deep.
- `line_not_object`: the line is JSON but not an object.
- `line_version`: version is an integer other than 1.
- `line_unknown_key`: a key the record does not know, at the top, in a section, in the evidence object or in a named category.
- `line_section_type`: a section is not a JSON object.
- `line_required`: version or a section is missing, or version or a required field is null or left out.
- `line_field_type`: a field breaks its type, its word list or its format; version is not an integer; or the attributes break their rules.
- `line_url_host`: source.url is not on source.host or a subdomain of it.
- `line_future`: collection.observed_at lies more than five minutes after the time of reading.

Each line stands alone: a refused line never stops the next one.

## Stock

The stock of a record is in_stock only when the record says in_stock and names where it was seen (stock_seen_in). A record that says in_stock without stock_seen_in is unknown. The words out_of_stock and preorder are kept as they are, and a record without a stock word is unknown. Stock that the page or feed does not state is never in stock.

## How a record is judged

A record that is read is judged against our own facts for its host. It gets one of four states and one of twenty reasons. The tests run in the order below, and the first reason that fires names the record.

The states:

- `refused`: the record is not accepted, whoever sends it.
- `held`: the record is not accepted as it stands; its reason says what holds it.
- `skipped`: we already collect this shop ourselves.
- `accepted`: the record passes every test.

The reasons:

- `past_refusal` (refused): the collector met a refusal at this host: a first status of 401, 403, 407, 429 or 503, the word check_page, or refusals_before of 1 or more.
- `disguised` (refused): the identity is disguised, or plain_browser with a method other than open_page.
- `host_closed` (refused): our own facts close the host.
- `robots_disallow` (refused): our reading of the host's robots file disallows the address, or the record's robots word is disallow.
- `terms_forbid` (refused): our reading of the host's terms is anything but allowed, or the record's terms word is forbidden.
- `terms_not_read` (held): we hold no facts for the host, or no verdict on its terms.
- `robots_not_read` (held): we hold no current reading of the host's robots file that covers the address.
- `method_unknown` (held): one of the seven collection fields is missing: method, client_name, identity, robots, first_status, refusals_before or evidence.
- `own_reader` (skipped): we already collect this shop ourselves; a shop never has two sources. Of the named categories, a record that names a category we do not collect ourselves is not skipped; it is held as category_not_live.
- `category_not_live` (held): the record's category is not live today, or the record is not a product of it (for perfume: its words do not name a perfume, or it is an accessory).
- `size_missing` (held): no size can be read and the category asks for a size (perfume does); for perfume a size is read in ml as a whole number from 1 to 5,000, in oz, or in g.
- `price_unclear` (held): the price kind is from or member; price_seen_in is missing; the method is search_extract; where the price was seen does not fit the method; list_amount is not above amount; or amount is not a price above zero.
- `currency_mismatch` (held): the currency or the market is not the one we hold for the host.
- `brand_unclear` (held): there is no brand, or no product can be named from the brand and the title.
- `copy_scent` (held): the record is a copy or an inspired scent, by its words or by inspired true.
- `bulk` (held): the pack is bulk, or the category counts the size as bulk (for perfume: the size is in grams, or the size is more than 250 ml).
- `not_retail` (held): the price kind is wholesale, or the pack is one the category does not sell as retail (for perfume: the pack is a tester, gift_set, refill, sample or decant, or its title or option words name such a pack, a set or a body product).
- `level_a` (accepted): read from a page (open_page or sitemap_page) with the price seen in both the structured data and the visible page.
- `level_b` (accepted): read from a feed (platform_feed or partner_export) with the price seen in the feed.
- `level_c` (accepted): accepted in any other way.

Our own reading of a shop's terms and robots file decides. A collector's refusing word refuses too. A collector's word that allows never outweighs our own reading.

A record collected past a refusal (a first status of 401, 403, 407, 429, 503, a check page, or a refusal before) or by a disguised tool is refused whoever sends it.

A record without its method, client name, identity, robots word, first status, refusals count and evidence is held.

## Same record, same sighting

Two lines are the same record when every field is equal (key order, white space and null against absent do not matter), except inside the object of a category not named above, where a key written as null and a key left out differ. The white space meant is that between JSON tokens; a text is compared as it was sent. A second line of the same record is counted as a repeat.

A sighting is one shop's listing with its size, shade and option seen at one time with one price and stock, whoever sent it; for makeup, the shade code counts too. The address of a sighting is its scheme, host and path.

## An example

A valid record, on one line (the host and every name in it are made up):

```json
{"version":1,"collector":{"name":"example-collector","run_id":"run-1","tool":"example tool","score":null},"source":{"host":"alpha.example.test","url":"https://alpha.example.test/p/slate-meadow","market":"XX","listing_id":"L1","variant_id":"V1"},"collection":{"method":"open_page","client_name":"ExampleReader/1.0","identity":"named","robots":"allow","first_status":200,"refusals_before":0,"observed_at":"2026-11-02T05:00:00Z","evidence":{"file":"page-1.html","sha256":"0000000000000000000000000000000000000000000000000000000000000000"}},"permission":{"terms":"allowed","terms_url":"https://alpha.example.test/terms","terms_read_at":"2026-11-01T05:00:00Z"},"product":{"category_text":"Perfume","title_text":"Slate Meadow Eau de Parfum 100ml","brand_text":"Testhouse Alpha","manufacturer_text":null},"identifiers":{"gtin":null,"mpn":null,"sku":"SM-100"},"variant":{"size_value":"100","size_unit":"ml","pack_kind":"retail","shade_text":null,"option_text":null},"attributes":{"perfume":{"concentration_text":"Eau de Parfum","gender_text":null,"inspired":false}},"offer":{"amount":"25.500","list_amount":null,"currency":"XTS","price_kind":"shelf","price_seen_in":"both","stock":"in_stock","stock_seen_in":"visible"}}
```

The example's digest of zeros is a placeholder: a real record carries the digest of its saved file.

Lines made from it that are refused, and the word each gets:

| change | refusal |
| --- | --- |
| the line cut off before its end | `line_not_json` |
| a byte that is not UTF-8 added at its end | `line_not_utf8` |
| a line longer than 65,536 bytes | `line_too_long` |
| a key written twice in one object | `line_not_json` |
| the line written as a JSON list | `line_not_object` |
| version 2 in place of 1 | `line_version` |
| a key the record does not know added to source | `line_unknown_key` |
| offer written as a list | `line_section_type` |
| offer.amount left out | `line_required` |
| offer.amount written as a JSON number | `line_field_type` |
| source.url on another host | `line_url_host` |
| observed_at a day after the time of reading | `line_future` |

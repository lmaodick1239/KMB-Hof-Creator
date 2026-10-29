'''
Treat excel workbook as SQL , i write SQL statement
'''

import io
import sqlite3

from mutagen.mp3 import MP3
import HOF
import requests
# import mutagen
import pydub

sqlite3.register_adapter(str, lambda s: s.encode("utf-8"))
a = sqlite3.connect(":memory:")

hof = HOF.HOF_Hanover("demo hof")

def clean_eigo(eigo:str):
    return eigo.replace("|","@").replace(">","@").replace("~","@").replace("!","@").replace("@"," ").replace("(","").replace(")","").strip()

def clean_tc_stopreporter(tc:str):
    return tc.replace("|","@").replace(">","@").strip()

def nameentostopreporter(nameen:str):
    outstr = nameen.replace("|","@").replace(">","@")
    if outstr.count("@")==2:
        outstr += "@"
    return outstr
global chinese_name_dict
chinese_name_dict = {} # {stop_name:name_tc}
rt_stopls_dict = {} # {route_type: ([stopid1, stopid2, ...],[stopid1, stopid2, ...])}


def process_stop_sequence(seq_row, route, bound, r_type):
    """Process a single sequence stop record and register needed stop reporter items."""
    stop_id = seq_row["stopid"]

    if stop_id.endswith("W"):
        # Welcome stop: terminus stopid found from max s (< 999) for this route, bound, type
        query_term = 'select * from Sequences where route = ? and BOUND = ? and type = ? and s < 999'
        term_candidates = a.execute(query_term, (route, bound, r_type)).fetchall()
        if term_candidates:
            max_s = max([row["s"] for row in term_candidates])
            terminus = [row for row in term_candidates if row["s"] == max_s - 1]
            if not terminus:
                terminus = [row for row in term_candidates if row["s"] == max_s]
            data_terminus_query = 'select * from Stops where stopid = ?'
            data_terminus_result = a.execute(data_terminus_query, (terminus[0]["stopid"],)).fetchone()
            data_terminus_name_en = clean_eigo(data_terminus_result["name_en"]).split()

            if len(data_terminus_name_en) < 2:
                terminus_code = data_terminus_name_en[0][0:2] if data_terminus_name_en else "XX"
            elif len(data_terminus_name_en) == 2:
                terminus_code = data_terminus_name_en[0][0:1] + data_terminus_name_en[1][0]
            else:
                terminus_code = "".join([word[0] for word in data_terminus_name_en])

            chinese_name_dict[f"~{route}_{terminus_code}"] = clean_tc_stopreporter(data_terminus_result["name_tc"])
            audio_tc = data_terminus_result["audio_tc"]
            audio_en = data_terminus_result["audio_en"]
            audio_pth = data_terminus_result["audio_pth"]
            dl_audios = [requests.get(url) for url in [audio_tc, audio_en, audio_pth]]
            audios = []
            for audio in dl_audios:
                seg = pydub.AudioSegment.from_file(io.BytesIO(audio.content))
                len_of_audio = MP3(io.BytesIO(audio.content)).info.length
                silence_duration = ((len_of_audio * 1000) + 0) // 1000 * 1000 - (len_of_audio * 1000)
                silence_segment = pydub.AudioSegment.silent(duration=silence_duration + 2000)
                audios.append(seg + silence_segment)

            hof.add_stopreporter(
                f"~{route}_{terminus_code}",
                nameentostopreporter(data_terminus_result["name_en"]),
                MP3(audios[0]).info.length,
                MP3(audios[1]).info.length,
                MP3(audios[2]).info.length,
                audios[0], audios[1], audios[2], -1, -1
            )
            return [f"~{route}_{terminus_code}"] #DPIP uses this station code like this stop name must be in first too!
        return []

    elif stop_id.endswith("G"):
        # Thank-you stop: derived from original terminus stop id
        data_terminus_query = 'select * from Stops where stopid = ?'
        data_terminus_result = a.execute(data_terminus_query, (stop_id,)).fetchone()
        orig_terminus_stopid = data_terminus_result["stopid"][0:len(data_terminus_result["stopid"]) - len(route) - 1]
        orig_terminus_query = 'select * from Stops where stopid = ?'
        orig_terminus_result = a.execute(orig_terminus_query, (orig_terminus_stopid,)).fetchone()
        data_terminus_name_en = clean_eigo(orig_terminus_result["name_en"]).split()

        if len(data_terminus_name_en) < 2:
            terminus_code = data_terminus_name_en[0][0:2] if data_terminus_name_en else "XX"
        elif len(data_terminus_name_en) == 2:
            terminus_code = data_terminus_name_en[0][0:1] + data_terminus_name_en[1][0]
        else:
            terminus_code = "".join([word[0] for word in data_terminus_name_en])

        chinese_name_dict[f"#{route}_{terminus_code}"] = clean_tc_stopreporter(data_terminus_result["name_tc"])
        audio_tc = data_terminus_result["audio_tc"]
        audio_en = data_terminus_result["audio_en"]
        audio_pth = data_terminus_result["audio_pth"]
        dl_audios = [requests.get(url) for url in [audio_tc, audio_en, audio_pth]]
        audios = []
        for audio in dl_audios:
            seg = pydub.AudioSegment.from_file(io.BytesIO(audio.content))
            len_of_audio = MP3(io.BytesIO(audio.content)).info.length
            silence_duration = ((len_of_audio * 1000) + 0) // 1000 * 1000 - (len_of_audio * 1000)
            silence_segment = pydub.AudioSegment.silent(duration=silence_duration + 2000)
            audios.append(seg + silence_segment)

        hof.add_stopreporter(
            f"#{route}_{terminus_code}",
            nameentostopreporter(data_terminus_result["name_en"]),
            MP3(audios[0]).info.length,
            MP3(audios[1]).info.length,
            MP3(audios[2]).info.length,
            audios[0], audios[1], audios[2], -1, -1
        )
        return [f"#{route}_{terminus_code}"]

    else:
        # Regular bus stop
        data_terminus_query = 'select * from Stops where stopid = ?'
        data_terminus_result = a.execute(data_terminus_query, (stop_id,)).fetchone()
        name_tc = data_terminus_result["name_tc"]
        name_en = data_terminus_result["name_en"]

        count_pages_nametc_8w = name_tc.replace("|", "@").replace(">", "@").count("@")
        count_pages_nametc_6w = name_tc.replace("|", "@").replace(">", "@").replace("~", "@").count("@")
        audio_tc = data_terminus_result["audio_tc"]
        audio_en = data_terminus_result["audio_en"]
        audio_pth = data_terminus_result["audio_pth"]
        dl_audios = [requests.get(url) for url in [audio_tc, audio_en, audio_pth]]
        audios = []
        for audio in dl_audios:
            seg = pydub.AudioSegment.from_file(io.BytesIO(audio.content))
            len_of_audio = MP3(io.BytesIO(audio.content)).info.length
            silence_duration = ((len_of_audio * 1000) + 0) // 1000 * 1000 - (len_of_audio * 1000)
            silence_segment = pydub.AudioSegment.silent(duration=silence_duration + 2000)
            audios.append(seg + silence_segment)

        if count_pages_nametc_8w == 2 and count_pages_nametc_6w == 2:
            lead = "!!"
        elif count_pages_nametc_8w == 1 and count_pages_nametc_6w == 2:
            lead = "~!"
        elif count_pages_nametc_8w == 1 and count_pages_nametc_6w == 1:
            lead = "!"
        elif count_pages_nametc_8w == 0 and count_pages_nametc_6w == 1:
            lead = "~"
        else:
            lead = ""

        if nameentostopreporter(name_en).count("@") == 3:
            tail = "!"
        else:
            tail = ""

        clean_en = nameentostopreporter(name_en).replace('@', ' ').strip()
        key_plain = f"{lead}{clean_en}{tail}"
        key_under = f"_{lead}{clean_en}{tail}"
        chinese_name = clean_tc_stopreporter(name_tc)

        if key_plain not in chinese_name_dict:
            chinese_name_dict[key_plain] = chinese_name
            hof.add_stopreporter(
                key_plain,
                nameentostopreporter(name_en),
                MP3(audios[0]).info.length,
                MP3(audios[1]).info.length,
                MP3(audios[2]).info.length,
                audios[0], audios[1], audios[2], -1, -1
            )
        if key_under not in chinese_name_dict:
            chinese_name_dict[key_under] = chinese_name
            hof.add_stopreporter(
                key_under,
                nameentostopreporter(name_en),
                MP3(audios[0]).info.length,
                MP3(audios[1]).info.length,
                MP3(audios[2]).info.length,
                audios[0], audios[1], audios[2], -1, -1
            )

        return [
            key_under,
            "_PleaseHoldTheHandrail_HKBTS_KMB",
            key_plain
        ]


# -------------------------------------------------------------
# Route Processing: Group by Route & Bound, then pair by Type
# -------------------------------------------------------------
query = 'select * from Routes'
routes = input("enter route numbers sep space:").split(" ")

for route in routes:
    # 1. Discover distinct bounds for this route in sequence appearance order
    query_bounds = 'select distinct BOUND from Sequences where route = ?'
    bounds = [row["BOUND"] for row in a.execute(query_bounds, (route,)).fetchall()]
    bound_out = bounds[0] if len(bounds) >= 1 else None
    bound_in = bounds[1] if len(bounds) >= 2 else None

    # 2. Discover all distinct service types for this route
    query_types = 'select distinct type from Sequences where route = ?'
    service_types = [row["type"] for row in a.execute(query_types, (route,)).fetchall()]

    # 3. For each service type, build outbound (ls1) and inbound (ls2) independently
    for r_type in service_types:
        # Direction 1 (Outbound)
        ls1 = []
        if bound_out:
            query_seq1 = 'select * from Sequences where route = ? and BOUND = ? and type = ? order by s'
            for seq_row in a.execute(query_seq1, (route, bound_out, r_type)).fetchall():
                ls1.extend(process_stop_sequence(seq_row, route, bound_out, r_type))

        # Direction 2 (Inbound) - separate list instance, uses bound_in explicitly
        ls2 = []
        if bound_in:
            query_seq2 = 'select * from Sequences where route = ? and BOUND = ? and type = ? order by s'
            for seq_row in a.execute(query_seq2, (route, bound_in, r_type)).fetchall():
                ls2.extend(process_stop_sequence(seq_row, route, bound_in, r_type))

        # Pairs Direction 1 and Direction 2 into an independent tuple.
        # If a service type only runs in one direction (e.g. morning peak), ls2 is naturally []
        rt_stopls_dict[f"{route}_{r_type}"] = (ls1, ls2)
    '''
    | ROUTE   | BOUND   | type     |
    | :------ | :------ | :------- |
    | **606** | 小西灣藍灣半島 | 正常       |
    | **606** | 小西灣藍灣半島 | 經彩霞道     |
    | **606** | 小西灣藍灣半島 | 不上耀東     |
    | **606** | 小西灣藍灣半島 | 經彩石里不上耀東 |
    | **606** | 小西灣藍灣半島 | 不入環翠道    |
    | **606** | 彩雲豐盛街   | 正常       |
    | **606** | 彩雲豐盛街   | 不上耀東     |
    | **606** | 彩雲豐盛街   | 不入環翠道    |
    we pair 606 | **606** | 小西灣藍灣半島 | 正常       | with | **606** | 彩雲豐盛街   | 正常       |, | **606** | 小西灣藍灣半島 | 不上耀東     | with | **606** | 彩雲豐盛街   | 不上耀東     |, etc
        
    '''
for route_type, (ls1, ls2) in rt_stopls_dict.items():
    hof.add_infosystem(False,True if len(ls2)>0 else False, route_type, ls1[-2] if len(ls1)>1 else None, ls2[-2] if len(ls2)>1 else None, ls1, ls2)


'''

'''







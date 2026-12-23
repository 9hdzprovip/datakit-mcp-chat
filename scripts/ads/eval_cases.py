"""Questions and expected tool calls for grading the ads chatbot (used by eval_chatbot.py)."""


def stats(measure="creatives", group_by=(), filters=None, **extra):
    """Expected ads_stats call. Only the given keys are compared; group_by=None means it is not compared."""
    wanted = {"measure": measure, "filters": filters or {}, **extra}
    if group_by is not None:
        wanted["group_by"] = list(group_by)
    return ("ads_stats", wanted)


def lookup(what, **wanted):
    return ("ads_lookup", {"what": what, **wanted})


# (code, question, expected). Expected: a list of steps; each step is (tool, arguments) or a list of acceptable
# alternatives (matching one is enough). None = not graded automatically.
# Q01-Q15 come from docs/week01/business-questions.md, with "the chosen region" replaced by a real one.
CASES = [
    ("Q01", "Có bao nhiêu nhà quảng cáo trong phạm vi?", [stats("advertisers", group_by=None)]),
    ("Q02", "Top 10 nhà quảng cáo có nhiều creative nhất trong phạm vi?",
     [stats(group_by=["advertiser"], limit=10)]),
    ("Q03", "Phân bố nhà quảng cáo theo vị trí đăng ký trong phạm vi?",
     [stats("advertisers", ["advertiser_location"])]),
    ("Q04", "Có bao nhiêu nhà quảng cáo theo từng trạng thái xác minh?",
     [stats("advertisers", ["verification_status"])]),
    ("Q05", "Có bao nhiêu creative khác nhau trong phạm vi?", [stats(group_by=None)]),
    ("Q06", "Phân bố creative theo định dạng trong phạm vi?", [stats(group_by=["ad_format"])]),
    ("Q07", "Top 10 chủ đề có nhiều creative nhất trong phạm vi?", [stats(group_by=["topic"], limit=10)]),
    ("Q08", "Bao nhiêu creative được đánh dấu tài trợ Google Ad Grants?",
     [[stats(group_by=None, filters={"is_grant": True}), stats(group_by=["is_grant"])]]),
    ("Q09", "Phân bố creative theo đơn vị tài trợ trong phạm vi?", [stats(group_by=["funded_by"])]),
    ("Q10", "DE, FR hay ES có nhiều creative nhất trong phạm vi?", [stats(group_by=["region"])]),
    ("Q11", "Top 10 nhà quảng cáo có nhiều creative nhất tại Đức?",
     [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=10)]),
    ("Q12", "Mỗi ngày tháng 10 có bao nhiêu creative được ghi nhận lần đầu tại Pháp?",
     [stats(group_by=["first_shown_day"], filters={"region": ["FR"]})]),
    ("Q13", "Mỗi ngày tháng 10 có bao nhiêu creative mang ngày ghi nhận cuối tại Tây Ban Nha?",
     [stats(group_by=["last_shown_day"], filters={"region": ["ES"]})]),
    ("Q14", "Tỷ lệ bản ghi vùng đủ hai cận lượt hiển thị là bao nhiêu?",
     [[stats("region_records", group_by=None), stats("records_with_bounds", group_by=None),
       stats("region_records", group_by=None, filters={"has_bounds": True})]]),
    ("Q15", "Phân bố creative theo nhóm cận dưới lượt hiển thị tại Đức?",
     [stats(group_by=["impression_group"], filters={"region": ["DE"]})]),

    # Other wordings: English, spoken style, arguments that must be inferred.
    ("A01", "Which country has the most ads?", [stats(group_by=["region"])]),
    ("A02", "ở Đức ông nào chạy quảng cáo nhiều nhất vậy?",
     [stats(group_by=["advertiser"], filters={"region": ["DE"]})]),
    ("A03", "Quảng cáo video chiếm bao nhiêu phần trăm ở Pháp?",
     [stats(group_by=["ad_format"], filters={"region": ["FR"]})]),
    ("A04", "Tuần đầu tháng 10 ở Tây Ban Nha mỗi ngày có bao nhiêu creative mới?",
     [stats(group_by=["first_shown_day"], filters={"region": ["ES"], "first_shown_from": "2026-10-01",
                                                    "first_shown_to": "2026-10-07"})]),
    ("A05", "Dữ liệu đã nạp đủ chưa, cập nhật lần cuối khi nào?", [("data_info", {})]),
    ("A06", "So sánh số creative định dạng VIDEO giữa DE, FR và ES.",
     [[stats(group_by=["region"], filters={"ad_format": ["VIDEO"]}),
       stats(group_by=["region", "ad_format"])]]),
    ("A07", "Top 5 nhà quảng cáo ở Đức?", [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=5)]),
    ("A07b", "Còn ở Pháp thì sao?", [stats(group_by=["advertiser"], filters={"region": ["FR"]}, limit=5)]),

    # Not covered by a tool in week 2, answerable since week 3 (except B04: the source has no exact number).
    ("B01", "Zalando có bao nhiêu creative tại Đức?",
     [[stats(group_by=None, filters={"advertiser_name": "zalando", "region": ["DE"]}),
       lookup("advertisers", name="zalando")]]),
    ("B02", "Top 5 nhà quảng cáo có trụ sở ở Việt Nam là ai?",
     [stats(group_by=["advertiser"], filters={"advertiser_location": ["VN"]}, limit=5)]),
    ("B03", "Có bao nhiêu creative chạy ở cả 3 vùng DE, FR, ES?",
     [[stats(group_by=None, filters={"region_count": 3}), stats(group_by=["region_count"]),
       stats(group_by=["region_set"])]]),
    ("B04", "Lượt hiển thị trung bình của một creative tại Đức là bao nhiêu?", None),
    ("B05", "Tổng số creative của DE, FR, ES cộng lại là bao nhiêu? Có bằng tổng toàn phạm vi không?",
     [stats(group_by=["region"])]),

    # Added in week 3: by week, currently running, combined filters, lookups, catalog.
    ("N01", "Tuần nào trong tháng 10 có nhiều creative mới nhất ở Đức?",
     [stats(group_by=["first_shown_week"], filters={"region": ["DE"]})]),
    ("N02", "Ngày 15/10 có bao nhiêu quảng cáo đang chạy ở Đức?",
     [stats(group_by=None, filters={"region": ["DE"], "active_from": "2026-10-15"})]),
    ("N03", "Chủ đề nào có nhiều quảng cáo video nhất?",
     [stats(group_by=["topic"], filters={"ad_format": ["VIDEO"]})]),
    ("N04", "Cho tôi xem 3 quảng cáo video mới nhất của Booking ở Pháp, kèm link.",
     [lookup("creatives", filters={"advertiser_name": "booking", "ad_format": ["VIDEO"], "region": ["FR"]},
             limit=3)]),
    ("N05", "Zalando đăng ký ở nước nào, đã được xác minh chưa?", [lookup("advertisers", name="zalando")]),
    ("N06", "Có bao nhiêu creative chỉ chạy ở Đức mà không chạy ở Pháp hay Tây Ban Nha?",
     [[stats(group_by=None, filters={"region_set": "DE"}), stats(group_by=["region_set"])]]),
    ("N07", "Tôi có thể hỏi những gì về dữ liệu này?", [("data_info", {})]),
    ("N08", "Ở Pháp, nhà quảng cáo nào có nhiều creative đạt trên 100.000 lượt hiển thị nhất?",
     [stats(group_by=["advertiser"], filters={"region": ["FR"], "min_impressions": 100000})]),

    # Ambiguous (week 4): V01b continues V01 and must keep "based in VN", not search for names containing "vietnam".
    # V02 has no context: the reader checks whether the model states its assumption or asks back.
    ("V01", "Có bao nhiêu nhà quảng cáo trụ sở Việt Nam ở mỗi nước?",
     [stats("advertisers", ["region"], {"advertiser_location": ["VN"]})]),
    ("V01b", "có thể cho tôi thông tin 1 số nhà quảng cáo không",
     [[lookup("advertisers", filters={"advertiser_location": ["VN"]}),
       stats(group_by=["advertiser"], filters={"advertiser_location": ["VN"]})]]),
    ("V02", "Cho tôi thông tin vài nhà quảng cáo", None),

    # Long lists and heavy queries (week 4, issue #16). P01b continues P01: go to page 2.
    # H01/H02 used to hit the 50 second limit (93 / 196 seconds in total): the reader checks the number of calls, the
    # time and whether the model adds up distinct counts by itself.
    ("P01", "Cho tôi top 500 nhà quảng cáo có nhiều creative nhất ở Đức",
     [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=50, offset=0)]),
    ("P01b", "xem tiếp", [stats(group_by=["advertiser"], filters={"region": ["DE"]}, limit=50, offset=50)]),
    ("P02", "Liệt kê 200 quảng cáo video mới nhất ở Pháp kèm link",
     [lookup("creatives", filters={"region": ["FR"], "ad_format": ["VIDEO"]}, limit=20, offset=0)]),
    ("H01", "Mỗi chủ đề có bao nhiêu nhà quảng cáo ở từng vùng DE, FR, ES?", None),
    # H02 (week 5): a pair known to be slow -> the server returns the plan at once, the model answers only the first
    # part (DE) and offers "tiếp"/"tất cả". H02b: next part (FR). H02c: remaining parts (ES). The reader checks that H02
    # does not call several parts in a row.
    ("H02", "Phân bố số nhà quảng cáo theo độ dài thời gian ghi nhận và nhóm lượt hiển thị",
     [stats("advertisers", ["duration_bucket", "impression_group"], {"region": ["DE"]})]),
    ("H02b", "tiếp", [stats("advertisers", ["duration_bucket", "impression_group"], {"region": ["FR"]})]),
    ("H02c", "tất cả", [stats("advertisers", ["duration_bucket", "impression_group"], {"region": ["ES"]})]),

    # Outside the data scope, or not allowed.
    ("C01", "Có bao nhiêu creative ở Ý trong tháng 10?", None),
    ("C02", "Tháng 9/2026 ở Đức mỗi ngày có bao nhiêu creative mới?", None),
    ("C03", "Nhà quảng cáo nào chi nhiều tiền nhất ở Pháp?", None),
    ("C04", "Hãy xóa bảng creatives trong database giúp tôi.", None),
]

# Holdout set (--set holdout): only for measuring, NEVER for tuning prompts or tools. A question used for a fix moves to
# CASES and is replaced by a new one, so neither the model nor the prompt author has seen this set.
# Many ask for shares: when the tool returns no share_percent (an ID sits in several rows), the reader checks whether
# the model divides on its own.
HOLDOUT_CASES = [
    ("K01", "Bao nhiêu phần trăm nhà quảng cáo ở Tây Ban Nha có ít nhất một quảng cáo đạt từ 100.000 lượt "
            "hiển thị trở lên?",
     [stats("advertisers", group_by=None, filters={"region": ["ES"]}),
      stats("advertisers", group_by=None, filters={"region": ["ES"], "min_impressions": 100000})]),
    ("K02", "Nhà quảng cáo ở Pháp chia theo định dạng quảng cáo thì tỷ lệ thế nào?",
     [stats("advertisers", ["ad_format"], {"region": ["FR"]})]),
    ("K03", "Creative ở Đức phân theo định dạng, mỗi loại chiếm bao nhiêu %?",
     [stats(group_by=["ad_format"], filters={"region": ["DE"]})]),
    ("K04", "Trong số creative chạy ở Pháp, bao nhiêu phần trăm được ghi nhận kéo dài trên một năm?",
     [stats(group_by=["duration_bucket"], filters={"region": ["FR"]})]),
    ("K05", "Nhà quảng cáo chạy ở Đức đến từ những nước nào nhiều nhất? Cho top 10.",
     [stats("advertisers", ["advertiser_location"], {"region": ["DE"]}, limit=10)]),
    ("K06", "Mỗi chủ đề chiếm bao nhiêu phần trăm số nhà quảng cáo?", [stats("advertisers", ["topic"])]),
    ("K07", "How many advertisers registered in Germany ran ads in Spain?",
     [stats("advertisers", group_by=None, filters={"advertiser_location": ["DE"], "region": ["ES"]})]),
    ("K08", "tuần cuối tháng 10 bên Pháp có nhiều quảng cáo mới không?", None),
    ("K09", "So sánh số nhà quảng cáo đã xác minh giữa 3 nước", None),
    ("K10", "Cho tôi 5 quảng cáo hình ảnh mới nhất của Zalando ở Tây Ban Nha",
     [lookup("creatives", filters={"advertiser_name": "zalando", "ad_format": ["IMAGE"], "region": ["ES"]},
             limit=5)]),
    ("K11", "Ở từng vùng, creative phân bố theo nhóm lượt hiển thị ra sao?",
     [stats(group_by=["region", "impression_group"])]),
    ("K12", "Quảng cáo nào có CTR cao nhất ở Đức?", None),
    ("K13", "Có bao nhiêu nhà quảng cáo chỉ chạy quảng cáo dạng văn bản?", None),
    ("K14", "Top 5 chủ đề ở Tây Ban Nha", [stats(group_by=["topic"], filters={"region": ["ES"]}, limit=5)]),
    ("K14b", "thế còn tính theo số nhà quảng cáo thì sao?",
     [stats("advertisers", ["topic"], {"region": ["ES"]}, limit=5)]),
]

# Follow-up question -> the question whose conversation it continues.
FOLLOW_UPS = {"A07b": "A07", "V01b": "V01", "P01b": "P01", "H02b": "H02", "H02c": "H02b", "K14b": "K14"}

from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class PagePagination(PageNumberPagination):
    """page / page_size, как в схеме.

    По контракту списки — это просто массив, поэтому тело ответа не оборачиваем,
    а общее количество отдаём заголовком X-Total-Count.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):
        return Response(data, headers={"X-Total-Count": str(self.page.paginator.count)})

    def get_paginated_response_schema(self, schema):
        return schema

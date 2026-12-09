from drf_spectacular.extensions import OpenApiAuthenticationExtension


class ApplicationKeyScheme(OpenApiAuthenticationExtension):
    target_class = 'up4pay.api.authentication.ApplicationKeyAuthentication'
    name = 'PaymentApplicationKey'

    def get_security_definition(self, auto_schema):
        return {'type': 'apiKey', 'in': 'header', 'name': 'Authorization',
                'description': 'PaymentKey application-code.secret — apenas servidor a servidor.'}

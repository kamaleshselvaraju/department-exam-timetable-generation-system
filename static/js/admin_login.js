function login() {

    fetch("/admin_login_check", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            username: document.getElementById("username").value,

            password: document.getElementById("password").value

        })

    })

        .then(res => res.json())

        .then(data => {

            if (data.success) {

                window.location.href = data.redirect || "/select_shift";

            }

            else {

                alert(data.message);

            }

        });

}

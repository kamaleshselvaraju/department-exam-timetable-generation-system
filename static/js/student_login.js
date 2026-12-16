
document.getElementById("login")
    .addEventListener("click", studentLogin);


function studentLogin() {

    let registerNumber =
        document.getElementById("register_number").value.trim();

    let password =
        document.getElementById("password").value.trim();

    let message =
        document.getElementById("message");


    message.textContent = "";


    if (registerNumber === "") {

        message.textContent =
            "Please enter Register Number.";

        return;

    }


    if (password === "") {

        message.textContent =
            "Please enter Password.";

        return;

    }


    fetch("/student_login_api", {

        method: "POST",

        headers: {

            "Content-Type": "application/json"

        },

        body: JSON.stringify({

            register_number: registerNumber,

            password: password

        })

    })

        .then(response => response.json())

        .then(data => {

            if (data.success) {

                message.textContent =
                    data.message;

                window.location.href =
                    data.redirect;

            }

            else {

                message.textContent =
                    data.message;

            }

        })

        .catch(error => {

            console.log("Student Login Error:", error);

            message.textContent =
                "Unable to connect to server.";

        });

}
